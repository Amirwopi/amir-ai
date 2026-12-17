"""Small Phase 1 command-line smoke client."""

import argparse
import asyncio

from app.config import get_settings
from app.inference import ChatMessage, LlamaCppProvider


async def run(prompt: str) -> int:
    settings = get_settings()
    async with LlamaCppProvider(settings) as provider:
        result = await provider.chat([ChatMessage(role="user", content=prompt)])
        print(result.content)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Send one prompt to a local llama-server.")
    parser.add_argument("prompt", help="Prompt to send")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args.prompt)))


if __name__ == "__main__":
    main()
