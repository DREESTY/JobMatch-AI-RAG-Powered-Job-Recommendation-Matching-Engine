import threading

from app.rag.embeddings import EmbeddingService, HashingEmbeddings


def test_a_search_does_not_wait_for_a_whole_import():
    entered, proceed, order = threading.Event(), threading.Event(), []

    class Slow(HashingEmbeddings):
        def embed_documents(self, texts):
            order.append(texts[0])
            if len(order) == 1:
                entered.set()
                proceed.wait(5)
            return super().embed_documents(texts)

    service = EmbeddingService(Slow(), "slow", (0.0, 1.0))
    many = [f"job {n}" for n in range(200)]
    importing = threading.Thread(target=service.embed, args=(many,))
    importing.start()
    assert entered.wait(5)
    searching = threading.Thread(target=service.embed, args=(["query"],))
    searching.start()
    searching.join(0.05)  # now waits for its turn
    proceed.set()
    searching.join(5)
    importing.join(5)
    assert order.index("query") < len(order) - 1


def test_turns_keep_the_order_of_the_texts():
    service = EmbeddingService(HashingEmbeddings(), "hashing", (0.0, 1.0))
    texts = [f"text number {n}" for n in range(40)]
    vectors = service.embed(texts)
    assert vectors.shape[0] == 40
    assert (vectors[37] == service.embed([texts[37]])[0]).all()
