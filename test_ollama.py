import ollama

MODEL = "llama3.2:3b"


def main():
    print(f"Testing {MODEL}...")

    resp = ollama.chat(
        model=MODEL,
        messages=[
            {"role": "user", "content": "say hello in exactly 3 words"}
        ],
        options={
            "temperature": 0.3,
            "num_ctx": 4096,
            "num_predict": 64,
        },
        keep_alive="30m",
    )

    reply = resp["message"]["content"].strip()
    print(f"\nModel reply: {reply}")
    print("\n✅ Ollama + llama3.2:3b working.")


if __name__ == "__main__":
    main()
