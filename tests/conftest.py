import sys
import types

import numpy as np

# Stand in for the embedding model so tests need neither torch nor a model download.
fake = types.ModuleType("sentence_transformers")


class SentenceTransformer:
    def __init__(self, *_):
        pass

    def encode(self, text, normalize_embeddings=True):
        vector = np.zeros(384)
        vector[sum(text.encode()) % 384] = 1.0
        return vector


fake.SentenceTransformer = SentenceTransformer
sys.modules["sentence_transformers"] = fake
