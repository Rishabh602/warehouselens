# Import Path to create reliable project paths
from pathlib import Path

# Import lru_cache so the vector store is loaded once, not on every question
from functools import lru_cache

# Import threading so only one thread builds the index at a time
import threading

# Import PDF loader for reading PDF knowledge-base files
from langchain_community.document_loaders import PyPDFLoader

# Import text splitter for breaking PDFs into smaller chunks
from langchain_text_splitters import RecursiveCharacterTextSplitter

# Import LangChain's embeddings interface so Chroma accepts our local model
from langchain_core.embeddings import Embeddings

# Import Chroma's built-in local embedding model (all-MiniLM-L6-v2, runs on CPU, free)
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

# Import Chroma vector database
from langchain_community.vectorstores import Chroma


# Local embeddings: no API key, no cost, same vectors locally and on Streamlit Cloud
class LocalEmbeddings(Embeddings):
    def __init__(self):
        self.model = DefaultEmbeddingFunction()

    # Convert many text chunks into vectors
    def embed_documents(self, texts):
        return [[float(x) for x in vector] for vector in self.model(texts)]

    # Convert one question into a vector
    def embed_query(self, text):
        return self.embed_documents([text])[0]


# Get project root folder: AI Journey
BASE_DIR = Path(__file__).resolve().parents[1]

# Your actual PDF folder path
KNOWLEDGE_BASE_DIR = BASE_DIR / "datasets" / "knowledge_base"

# Folder where ChromaDB will be stored locally
VECTOR_DB_DIR = BASE_DIR / "vector_db"


# Load all PDF files from datasets/knowledge_base
def load_pdf_documents():
    # Store all loaded PDF pages
    documents = []

    # Find all PDFs in the knowledge_base folder
    pdf_files = list(KNOWLEDGE_BASE_DIR.glob("*.pdf"))

    # Stop if no PDFs are found
    if not pdf_files:
        raise FileNotFoundError(f"No PDF files found in: {KNOWLEDGE_BASE_DIR}")

    # Load each PDF one by one
    for pdf_file in pdf_files:
        # Create PDF loader
        loader = PyPDFLoader(str(pdf_file))

        # Load PDF pages as LangChain documents
        pdf_documents = loader.load()

        # Add source file name to metadata for traceability
        for doc in pdf_documents:
            doc.metadata["source_file"] = pdf_file.name

        # Add loaded pages to final list
        documents.extend(pdf_documents)

    # Return all PDF page documents
    return documents


# Split PDF documents into smaller chunks for retrieval
def chunk_documents(documents, chunk_size=800, chunk_overlap=120):
    # Create chunking logic
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap
    )

    # Split documents into chunks
    chunks = text_splitter.split_documents(documents)

    # Return document chunks
    return chunks


# Build and save ChromaDB vector database
def build_vector_store():
    # Load PDF documents
    documents = load_pdf_documents()

    # Split documents into chunks
    chunks = chunk_documents(documents)

    # Empty the old index first: Chroma ADDS to an existing one, so rebuilding used to store every chunk twice
    # (deleting through Chroma, because Windows locks the folder while the database is open)
    if VECTOR_DB_DIR.exists():
        Chroma(persist_directory=str(VECTOR_DB_DIR), embedding_function=LocalEmbeddings()).delete_collection()

    # Create vector database from chunks (Chroma saves to disk automatically)
    vector_store = Chroma.from_documents(
        documents=chunks,
        embedding=LocalEmbeddings(),
        persist_directory=str(VECTOR_DB_DIR)
    )

    # Return vector store
    return vector_store


# Only one thread may build or open the index at a time. Without this, two searches at the same moment
# on a fresh deploy (the CrewAI briefing does that) both built it, one deleted the other's work, and the
# index stayed EMPTY: every SOP answer then failed until the next restart.
_INDEX_LOCK = threading.Lock()


# Load ChromaDB, building it first if it does not exist yet (e.g. fresh Streamlit Cloud deploy)
@lru_cache(maxsize=1)
def load_vector_store():
    with _INDEX_LOCK:
        # vector_db/ is not in git, so the first run has to build it
        if not VECTOR_DB_DIR.exists():
            return build_vector_store()

        # Load saved ChromaDB folder with the local embedding model
        vector_store = Chroma(
            persist_directory=str(VECTOR_DB_DIR),
            embedding_function=LocalEmbeddings()
        )

        # Self-repair: an index left empty by an interrupted build is rebuilt
        if vector_store._collection.count() == 0:
            return build_vector_store()

        return vector_store


# Retrieve relevant PDF context for a user question
def retrieve_context(question, k=4):
    # Load vector store
    vector_store = load_vector_store()

    # Search for most relevant chunks
    docs = vector_store.similarity_search(question, k=k)

    # Format retrieved chunks with source file names
    context = "\n\n".join(
        [
            f"Source: {doc.metadata.get('source_file', 'Unknown')}\n{doc.page_content}"
            for doc in docs
        ]
    )

    # Return retrieved context
    return context


# Run quick test only when this file is executed directly
if __name__ == "__main__":
    # Show configured PDF folder
    print(f"Knowledge base folder: {KNOWLEDGE_BASE_DIR}")

    # Build vector store from PDFs
    print("Building ChromaDB vector store...")
    build_vector_store()

    # Test retrieval
    question = "What actions should be taken for high overtime?"

    # Retrieve context for the test question
    context = retrieve_context(question)

    # Print retrieved context
    print("\nRetrieved Context:")
    print(context)