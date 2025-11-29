"""
main.py
Simple CLI interface for Otaku Concierge Pro.

Usage:
    export GOOGLE_API_KEY="your_gemini_key"
    python main.py
"""

import asyncio

from google.adk.runners import InMemoryRunner

from agent import root_agent


async def chat_loop():
    print("🎬 Otaku Concierge Pro (Local) 🎬")
    print("Type 'exit' or 'quit' to stop.\n")

    runner = InMemoryRunner(agent=root_agent)

    while True:
        user_input = input("You > ").strip()
        if user_input.lower() in {"exit", "quit"}:
            print("👋 Goodbye!")
            break

        # run_debug returns a final string response
        try:
            response = await runner.run_debug(user_input)
            print(f"AI  > {response}\n")
        except Exception as e:
            print(f"⚠️ Error: {e}\n")


if __name__ == "__main__":
    asyncio.run(chat_loop())
