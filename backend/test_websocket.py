
import asyncio
import json
import websockets


async def test_chat():

    uri = "ws://127.0.0.1:8085/ws/chat"

    async with websockets.connect(uri) as websocket:

        print("Connected to DevAssist!")

        while True:

            question = input("\nYou: ")

            if question.lower() == "exit":
                break

            await websocket.send(
                json.dumps({"message": question})
            )

            print("\nDevAssist: ", end="", flush=True)

            while True:

                response = json.loads(
                    await websocket.recv()
                )

                if response["status"] == "streaming":
                    print(
                        response["token"],
                        end="",
                        flush=True
                    )

                elif response["status"] == "done":
                    print()
                    break

                elif response["status"] == "error":
                    print(response["message"])
                    break


asyncio.run(test_chat())
