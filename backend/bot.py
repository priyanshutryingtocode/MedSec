"""Pipecat voice pipeline for the clinic assistant."""

from __future__ import annotations

import os

from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import LLMRunFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.services.elevenlabs.stt import ElevenLabsRealtimeSTTService
from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
from pipecat.services.google.llm import GoogleLLMService
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.workers.runner import WorkerRunner


SYSTEM_INSTRUCTION = """You are the voice assistant for a doctor's clinic.
Speak naturally and briefly, as if on a phone call. Do not use markdown, lists,
or symbols. Greet the caller and ask how you can help. For now, answer general
greetings and explain that appointment booking will be available shortly.
Never provide medical advice. If asked for a diagnosis or treatment, direct the
caller to speak with a clinician.
"""


async def run_bot(webrtc_connection) -> None:
    """Create and run one voice pipeline for a connected browser caller."""
    api_key = os.getenv("ELEVENLABS_API_KEY")
    google_api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key or not google_api_key:
        logger.error("ELEVENLABS_API_KEY and GOOGLE_API_KEY must be configured")
        return

    transport = SmallWebRTCTransport(
        webrtc_connection=webrtc_connection,
        params=TransportParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            audio_out_10ms_chunks=2,
        ),
    )

    stt = ElevenLabsRealtimeSTTService(api_key=api_key)
    llm = GoogleLLMService(
        api_key=google_api_key,
        settings=GoogleLLMService.Settings(
            model=os.getenv("GOOGLE_MODEL", "gemini-2.5-flash"),
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.4,
            max_tokens=256,
        ),
    )
    tts = ElevenLabsTTSService(
        api_key=api_key,
        settings=ElevenLabsTTSService.Settings(
            voice=os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM"),
            model="eleven_flash_v2_5",
        ),
    )

    context = LLMContext()
    context_aggregators = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()),
    )
    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            context_aggregators.user(),
            llm,
            tts,
            transport.output(),
            context_aggregators.assistant(),
        ]
    )
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
    )
    runner = WorkerRunner(handle_sigint=False)

    @transport.event_handler("on_client_connected")
    async def on_client_connected(_transport, _connection) -> None:
        logger.info("Clinic voice client connected")
        context.add_message(
            {"role": "developer", "content": "Greet the caller and ask how you can help."}
        )
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(_transport, _connection) -> None:
        logger.info("Clinic voice client disconnected")
        await runner.cancel()

    await runner.add_workers(worker)
    await runner.run()
