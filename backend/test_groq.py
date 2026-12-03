import os
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

client = Groq(
    api_key=os.getenv("GROQ_API_KEY")
)

response = client.chat.completions.create(
    model=os.getenv("GROQ_MODEL"),
    messages=[
        {
            "role": "system",
            "content": "You are a programming assistant."
        },
        {
            "role": "user",
            "content": "Write a Python program to add two numbers."
        }
    ]
)

print(response.choices[0].message.content)