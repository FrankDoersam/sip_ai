"""FRITZ!Box SIP to Gemini Live using native Pipecat/baresip (no custom RTP)."""
import json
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

from pipecat.frames.frames import LLMRunFrame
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
    return path.read_text(encoding="utf-8").strip() + "\n" + (\n        "Du bist die Telefonannahme der Grundstücksgemeinschaft Dörsam. "\n        "Die erste Ansage muss exakt dem vorgegebenen Begrüßungstext entsprechen. "\n        "Keine zusätzlichen Worte vor oder nach der Ansage. Danach warte auf den Anrufer. "\n        "Erfinde keine bestätigte Speicherung oder Weiterleitung von Nachrichten."\n    )


async def bot(args: RunnerArguments):
    configure_logging()
    logger.info("SIP REGISTER starting: {}@{} transport={}", CONFIG["sip"]["username"], CONFIG["sip"]["host"], CONFIG["sip"].get("transport", "udp"))
    transport = await create_transport(
        args,
        {"sip": lambda: SIPParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            audio_out_sample_rate=16000,
            auto_answer=True,
        )},
    )
    settings_args = {
        "voice": CONFIG["gemini"].get("voice", "Kore"),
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
    registration_started = time.monotonic()

    @transport.event_handler("on_dialin_ready")
    async def registered(transport, aor):
        logger.info("SIP REGISTER OK – authentication successful; waiting for calls: {} (pipeline preparation + registration {:.2f}s)", aor, time.monotonic() - registration_started)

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
        logger.info("SIP call connected – requesting Gemini greeting; model={} voice={}", CONFIG["gemini"].get("model") or "Pipecat default", CONFIG["gemini"].get("voice", "Kore"))
        context.add_message({
            "role": "developer",
            "content": "Sprich jetzt ausschließlich diesen Text wortgetreu auf Deutsch, ohne Zusätze. Danach warte: " + GREETING,
        })
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")
    async def disconnected(transport, client):
        logger.info("SIP call ended; duration={}s", round(time.monotonic() - call_started, 1) if call_started is not None else "unknown")
        await runner.cancel()

    @transport.event_handler("on_dialin_error")
    async def dialin_error(transport, data):
        logger.error("Incoming SIP call error: {}", data.get("errorMsg", "unknown"))
        await runner.cancel()

    logger.info("SIP pipeline starting")
    try:
        await runner.run()
    finally:
        logger.info("SIP pipeline stopped")
        logger.complete()


if __name__ == "__main__":
    from pipecat.runner.run import main
    main()
