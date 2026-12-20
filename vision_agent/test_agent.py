

from pathlib import Path
import argparse
import asyncio
import uuid
import time as tm
from vision_agent.agent import analyze
from simple_voice_interview.diagrams import save_diagram, database_path


def main():

    parser = argparse.ArgumentParser(description="Analyze a diagram and save its schema for evaluation")
    parser.add_argument("--image", type=Path, default=Path(__file__).parent / "test2.png")
    parser.add_argument("--room-name", default=f"vision-test-{uuid.uuid4().hex}", help="Use the interview room name to link this analysis to its evaluation")
    args = parser.parse_args()
    image_path = args.image

    result = analyze(image_path)
    asyncio.run(save_diagram(args.room_name, result.model_dump(mode="json")))
    print(f"Saved analysis: database={database_path()} room_name={args.room_name}")

    print("\n========== VISION AGENT RESULT ==========\n")

    print(result)

    print("\n=========================================\n")


if __name__ == "__main__":
    start_time = tm.time()
    main()
    end_time = tm.time()
    print(f"\nTime taken: {end_time - start_time} seconds")
