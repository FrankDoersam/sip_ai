"""FRITZ!Box SIP to Gemini Live using native Pipecat/baresip (no custom RTP)."""
import asyncio
import json
import signal
import os
import sys
import time
from pathlib import Path

from loguru import logger

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config" / "config.json"


def load_config():
    if not CONFIG_FILE.exists():
        raise SystemExit(
            "config/config.json fehlt: cp config/config.example.json config/config.json"
        )
    with CONFIG_FILE.open(encoding="utf-8") as file:
        cfg = json.load(file)
    sip, ai = cfg["sip"], cfg["gemini"]
    for field in ("host", "username", "password"):
        if not str(sip.get(field, "")).strip() or sip[field] in ("SIP_BENUTZERNAME", "SIP_PASSWORT"):
            raise SystemExit(f"SIP-Konfiguration: {field} fehlt.")
    if not ai.get("api_key") or ai["api_key"] == "GOOGLE_API_KEY":
        raise SystemExit("Gemini-Konfiguration: api_key fehlt.")
    env = {
        "SIP_USER": sip["username"],
        "SIP_PASS": sip["password"],
        "SIP_DOMAIN": sip["host"],
        "SIP_TRANSPORT": sip.get("transport", "udp"),
        "SIP_REG_INTERVAL": sip.get("registration_interval", 240),
        "SIP_STUN_SERVER": sip.get("stun_server", "off"),
        "SIP_AUDIO_CODECS": ",".join(sip.get("codecs", [])),
        "SIP_JITTER_BUFFER": sip.get("jitter_buffer", "adaptive:40-200"),
        "SIP_RTP_TIMEOUT": sip.get("rtp_timeout", 30),
        "SIP_NATIVE_LOG_LEVEL": cfg.get("agent", {}).get("native_log_level", "warning"),
        "GOOGLE_API_KEY": ai["api_key"],
    }
    env["SIP_TRACE"] = "0"
    # The runner reads the environment; never print passwords or tokens.
    for key, value in env.items():
        if value is not None and value != "":
            os.environ[key] = str(value)
    return cfg


CONFIG = load_config()
AGENT = CONFIG.get("agent", {})
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)
def configure_logging():
    # Pipecat's CLI replaces Loguru sinks in main(); restore them inside bot().
    logger.remove()
    level = AGENT.get("log_level", "INFO")
    logger.add(sys.stderr, level=level, diagnose=False, backtrace=False)
    logger.add(
        LOG_DIR / "sip-ai.log",
        rotation=AGENT.get("log_rotation", "10 MB"),
        retention=AGENT.get("log_retention", "7 days"),
        level=level,
        enqueue=True,
        diagnose=False,
        backtrace=False,
    )


configure_logging()
logger.info("SIP agent boot: registrar={} username={} (secrets hidden)",
            CONFIG["sip"]["host"], CONFIG["sip"]["username"])

from pipecat.frames.frames import LLMRunFrame, OutputAudioRawFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineWorker, ProcessorUnusablePolicy
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.services.google.gemini_live.llm import GeminiLiveLLMService
from pipecat.transports.sip.transport import SIPParams
from pipecat.workers.runner import WorkerRunner


GREETING = "Willkommen bei der Grundstücksgemeinschaft Dörsam. Wie kann ich Ihnen helfen? Wir notieren den Grund Ihres Anrufs und rufen Sie zu einem späteren Zeitpunkt zurück."


def system_prompt():
    path = ROOT / AGENT.get("system_prompt_file", "config/system_prompt.txt")
    return path.read_text(encoding="utf-8").strip() + chr(10) + (
        "Du bist die Telefonannahme der Grundstücksgemeinschaft Dörsam. "
        "Die erste Ansage muss exakt dem vorgegebenen Begrüßungstext entsprechen. "
         "Sprich warm, natürlich und flüssig auf Hochdeutsch, mit normalem Gesprächstempo und natürlichen Satzpausen. "
        "Keine übertriebene Artikulation oder künstlich gedehnte Silben. "
        "Keine zusätzlichen Worte vor oder nach der Ansage. Danach warte auf den Anrufer. "
        "Erfinde keine bestätigte Speicherung oder Weiterleitung von Nachrichten."
    )


async def bot(args: RunnerArguments, stop_event=None, previous_end=None):
    configure_logging()
    logger.info("SIP REGISTER starting: {}@{} transport={}", CONFIG["sip"]["username"], CONFIG["sip"]["host"], CONFIG["sip"].get("transport", "udp"))
    transport = await create_transport(
        args,
        {"sip": lambda: SIPParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            audio_out_sample_rate=24000,
            auto_answer=True,
        )},
    )
    settings_args = {
        "voice": CONFIG["gemini"].get("voice", "Sulafat"),
        "system_instruction": system_prompt(),
    }
    if CONFIG["gemini"].get("model"):
        settings_args["model"] = CONFIG["gemini"]["model"]
    llm = GeminiLiveLLMService(
        api_key=os.environ["GOOGLE_API_KEY"],
        settings=GeminiLiveLLMService.Settings(**settings_args),
    )
    context = LLMContext()
    user_agg, assistant_agg = LLMContextAggregatorPair(context)
    pipeline = Pipeline([
        transport.input(),
        user_agg,
        llm,
        transport.output(),
        assistant_agg,
    ])
    worker = PipelineWorker(
        pipeline,
        idle_timeout_secs=args.pipeline_idle_timeout_secs,
        processor_unusable_policy=ProcessorUnusablePolicy.END,
    )
    runner = WorkerRunner(handle_sigint=args.handle_sigint)
    await runner.add_workers(worker)

    call_started = None
    call_ended = None
    registration_started = time.monotonic()

    @transport.event_handler("on_dialin_ready")
    async def registered(transport, aor):
        logger.info("SIP REGISTER OK – authentication successful; waiting for calls: {} (pipeline preparation + registration {:.2f}s)", aor, time.monotonic() - registration_started)

        if previous_end is not None:
            logger.info("SIP REARM TIME: {:.3f}s since previous hangup", time.monotonic() - previous_end)

    @transport.event_handler("on_call_state_updated")
    async def call_state(transport, state):
        if state == "ringing":
            logger.info("SIP INCOMING CALL – INVITE / ringing")
        else:
            logger.info("SIP call state: {}", state)

    @transport.event_handler("on_dialin_connected")
    async def answered(transport, data):
        logger.info("SIP INCOMING CALL ANSWERED – RTP media received")
        info = transport.connection.audio_info()
        if info is not None:
            logger.info("SIP negotiated audio: {}", info)

    @transport.event_handler("on_call_quality_stats")
    async def quality(transport, stats):
        logger.info("SIP RTP QUALITY: {}", stats)

    @transport.event_handler("on_dialin_warning")
    async def warning(transport, data):
        logger.warning("SIP MEDIA WARNING: {}", data.get("errorMsg", "unknown") if isinstance(data, dict) else data)

    @transport.event_handler("on_error")
    async def error(transport, error):
        logger.error("SIP ERROR: {}", error)

    @transport.event_handler("on_dialin_stopped")
    async def stopped(transport, data):
        reason = data.get("reason", "unknown") if isinstance(data, dict) else str(data)
        if "cause=16" in reason:
            logger.info("SIP HANGUP: normal call clearing (Q.850 cause 16)")
        else:
            logger.info("SIP HANGUP: reason={}", reason)

    @transport.event_handler("on_client_connected")
    async def connected(transport, client):
        nonlocal call_started
        call_started = time.monotonic()
        logger.info("SIP call connected – requesting Gemini greeting; model={} voice={}", CONFIG["gemini"].get("model") or "Pipecat default", CONFIG["gemini"].get("voice", "Sulafat"))
        delay = max(0, min(2000, int(AGENT.get("greeting_delay_ms", 500))))
        pre_roll = max(0, min(1000, int(AGENT.get("greeting_preroll_ms", 200))))
        logger.info("SIP greeting audio warmup: {} ms wait, {} ms PCM silence", delay, pre_roll)
        await asyncio.sleep(delay / 1000)
        if call_ended is not None or (stop_event is not None and stop_event.is_set()):
            return
        if pre_roll:
            await transport.output().send_audio(OutputAudioRawFrame(
                audio=bytes(24000 * 2 * pre_roll // 1000),
                sample_rate=24000, num_channels=1,
            ))
            await asyncio.sleep(pre_roll / 1000)
        if call_ended is not None or (stop_event is not None and stop_event.is_set()):
            return
        context.add_message({
            "role": "developer",
            "content": "Sprich jetzt ausschließlich diesen Text wortgetreu auf Deutsch, ohne Zusätze. Danach warte: " + GREETING,
        })
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")
    async def disconnected(transport, client):
        nonlocal call_ended
        call_ended = time.monotonic()
        logger.info("SIP call ended; duration={}s", round(time.monotonic() - call_started, 1) if call_started is not None else "unknown")
        await runner.cancel()

    @transport.event_handler("on_dialin_error")
    async def dialin_error(transport, data):
        logger.error("Incoming SIP call error: {}", data.get("errorMsg", "unknown"))
        await runner.cancel()

    logger.info("SIP pipeline starting")
    async def stop_when_requested():
        await stop_event.wait()
        await runner.cancel()

    stopper = asyncio.create_task(stop_when_requested()) if stop_event is not None else None
    try:
        await runner.run()
    finally:
        if stopper is not None:
            stopper.cancel()
            await asyncio.gather(stopper, return_exceptions=True)
        logger.info("SIP pipeline stopped")
        await logger.complete()
    return call_ended


async def serve():
    from pipecat.runner.sip import SIPClientConfig, sip_runner_arguments

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    account = SIPClientConfig(
        user=os.environ["SIP_USER"], password=os.environ["SIP_PASS"],
        domain=os.environ["SIP_DOMAIN"], transport=os.environ["SIP_TRANSPORT"],
    )
    previous_end = None
    while not stop.is_set():
        args = sip_runner_arguments(account)
        args.handle_sigint = False
        args.handle_sigterm = False
        args.pipeline_idle_timeout_secs = None
        try:
            previous_end = await bot(args, stop, previous_end)
            delay = 0 if previous_end is not None else 2
        except Exception as exc:
            logger.error("SIP session failed: {}; retrying in 3s", type(exc).__name__)
            previous_end = None
            delay = 3
        if delay and not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
    logger.info("SIP service stopped")
    await logger.complete()


if __name__ == "__main__":
    asyncio.run(serve())
