
import asyncio

from app.database.mongodb import (
    connect_to_mongo,
    close_mongo_connection,
)
from app.knowledge.analysis_retrieval import retrieve_for_analysis
from app.knowledge.context_builder import build_context


DOCUMENT_ID = "135aaf933b7240f3ad2faf7a165e4684"


async def main():
    try:
        print("Connecting to MongoDB...")
        await connect_to_mongo()
        print("MongoDB connected successfully.")

        print("\nRunning analysis retrieval...")
        result = await retrieve_for_analysis(DOCUMENT_ID)

        print("\nTOTAL UNIQUE RETRIEVED CHUNKS:", len(result.chunks))

        context = build_context(result, max_chars=12000)

        included = {
            (item.chunk_index, item.page_number)
            for item in context.evidence
        }

        print("INCLUDED CHUNKS:", len(context.evidence))
        print(
            "EVIDENCE CHARACTERS:",
            sum(len(item.text) for item in context.evidence),
        )
        print("FINAL CONTEXT CHARACTERS:", len(context.text))
        print("TRUNCATED:", context.truncated)

        print("\n--- RETRIEVED CHUNKS ---")

        for chunk in result.chunks:
            status = (
                "INCLUDED"
                if (chunk.chunk_index, chunk.page_number) in included
                else "EXCLUDED"
            )

            print(
                f"Chunk={chunk.chunk_index} "
                f"Page={chunk.page_number} "
                f"Score={chunk.score:.4f} "
                f"Status={status}"
            )

        print("\n--- EVIDENCE LABELS ---")

        for item in context.evidence:
            print(
                f"{item.label}: "
                f"chunk={item.chunk_index}, "
                f"page={item.page_number}, "
                f"score={item.score:.4f}"
            )

    finally:
        await close_mongo_connection()
        print("\nMongoDB connection closed.")


if __name__ == "__main__":
    asyncio.run(main())
