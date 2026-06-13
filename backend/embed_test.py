import time
import ingestion
import retriever

print('loading sample repo...')
chunks = ingestion.load_repo('sample_repo')
print('chunks found:', len(chunks))
if not chunks:
    print('no chunks');
    raise SystemExit(1)

print('calling embed...')
start = time.time()
emb = retriever.embed(chunks[0]['code'])
end = time.time()
print('embed done in', end-start)
print('embedding length:', len(emb))
print('first 8 values:', emb[:8])
