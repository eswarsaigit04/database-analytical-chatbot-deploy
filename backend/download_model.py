import os
import urllib.request
import tarfile

def download_and_extract_model():
    model_dir = os.path.expanduser("~/.cache/chroma/onnx_models/all-MiniLM-L6-v2")
    os.makedirs(model_dir, exist_ok=True)
    tar_path = os.path.join(model_dir, "onnx.tar.gz")
    url = "https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz"
    
    # Download with a longer timeout and no httpx dependency
    if not os.path.exists(os.path.join(model_dir, "onnx", "model.onnx")):
        print(f"Downloading {url} to {tar_path}...", flush=True)
        # Using urllib which is more resilient to slow connections than httpx default 5s timeout
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=600) as response, open(tar_path, 'wb') as out_file:
            # Chunked reading
            chunk_size = 8192
            downloaded = 0
            while True:
                chunk = response.read(chunk_size)
                if not chunk:
                    break
                out_file.write(chunk)
                downloaded += len(chunk)
                
        print(f"Downloaded {downloaded} bytes. Extracting...", flush=True)
        with tarfile.open(tar_path, "r:gz") as tar:
            
            def is_within_directory(directory, target):
                
                abs_directory = os.path.abspath(directory)
                abs_target = os.path.abspath(target)
            
                prefix = os.path.commonprefix([abs_directory, abs_target])
                
                return prefix == abs_directory
            
            def safe_extract(tar, path=".", members=None, *, numeric_owner=False):
            
                for member in tar.getmembers():
                    member_path = os.path.join(path, member.name)
                    if not is_within_directory(path, member_path):
                        raise Exception("Attempted Path Traversal in Tar File")
            
                tar.extractall(path, members, numeric_owner=numeric_owner) 
                
            
            safe_extract(tar, model_dir)
        print("Extraction complete.", flush=True)

if __name__ == "__main__":
    download_and_extract_model()
    # Verify it works
    from chromadb.utils import embedding_functions
    print("Testing embedding function...", flush=True)
    ef = embedding_functions.DefaultEmbeddingFunction()
    res = ef(["test"])
    print(f"Success. Vector length: {len(res[0])}", flush=True)
