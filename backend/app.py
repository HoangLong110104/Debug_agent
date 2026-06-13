import os
import hashlib
import sys
import shutil
import tempfile

from flask import Flask, request, jsonify
from git import Repo

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import retriever
import db
import ingestion

app = Flask(__name__)

CLONE_ROOT = os.path.join(ROOT_DIR, '.clones')
UPLOAD_ROOT = os.path.join(ROOT_DIR, '.uploads')


def _is_git_url(repo_value):
    value = (repo_value or '').strip().lower()
    return value.startswith('http://') or value.startswith('https://') or value.endswith('.git')


def _clone_repo(repo_value):
    os.makedirs(CLONE_ROOT, exist_ok=True)
    repo_hash = hashlib.sha1(repo_value.encode('utf-8')).hexdigest()[:12]
    clone_dir = tempfile.mkdtemp(prefix=f'{repo_hash}_', dir=CLONE_ROOT)

    Repo.clone_from(repo_value, clone_dir)
    return clone_dir


def _safe_join_upload(root_dir, relative_path):
    normalized = os.path.normpath(relative_path).lstrip('\\/')
    if not normalized or normalized.startswith('..') or os.path.isabs(normalized):
        raise ValueError(f'invalid uploaded path: {relative_path}')

    target_path = os.path.abspath(os.path.join(root_dir, normalized))
    root_dir_abs = os.path.abspath(root_dir)
    if not target_path.startswith(root_dir_abs + os.sep) and target_path != root_dir_abs:
        raise ValueError(f'invalid uploaded path: {relative_path}')

    return target_path


def _materialize_uploaded_folder(uploaded_files):
    if not uploaded_files:
        raise ValueError('missing uploaded folder files')

    os.makedirs(UPLOAD_ROOT, exist_ok=True)
    upload_dir = tempfile.mkdtemp(prefix='folder_', dir=UPLOAD_ROOT)

    saved_count = 0
    for uploaded_file in uploaded_files:
        relative_path = getattr(uploaded_file, 'filename', '') or ''
        if not relative_path:
            continue

        target_path = _safe_join_upload(upload_dir, relative_path)
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        uploaded_file.save(target_path)
        saved_count += 1

    if saved_count == 0:
        raise ValueError('no files found in uploaded folder')

    return upload_dir


def _resolve_repo_source(repo_value):
    repo_value = (repo_value or '').strip()
    if not repo_value:
        raise ValueError('missing repo or folder')

    if _is_git_url(repo_value):
        return repo_value, _clone_repo(repo_value)

    local_path = repo_value
    if not os.path.isabs(local_path):
        local_path = os.path.abspath(os.path.join(ROOT_DIR, local_path))

    if not os.path.isdir(local_path):
        raise ValueError(f'local folder not found: {repo_value}')

    return repo_value, local_path


@app.route('/api/ingest', methods=['POST'])
def ingest_repo():
    data = request.get_json(silent=True) or {}
    repo = data.get('repo') or data.get('folder') or ''
    uploaded_files = request.files.getlist('files')

    try:
        if uploaded_files:
            repo_key = (data.get('repo') or data.get('folder') or 'uploaded-folder').strip() or 'uploaded-folder'
            source_folder = _materialize_uploaded_folder(uploaded_files)
        else:
            repo_key, source_folder = _resolve_repo_source(repo)

        db.init_db()
        db.delete_repo(repo_key)
        chunks = ingestion.load_repo(source_folder)
        ingestion.insert_chunks(chunks, repo_key)
        return jsonify({
            'ok': True,
            'repo': repo_key,
            'source_folder': source_folder,
            'files': len({c['file'] for c in chunks}),
            'chunks': len(chunks)
        })
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@app.route('/api/reset-repo', methods=['POST'])
def reset_repo():
    data = request.get_json() or {}
    repo = data.get('repo') or data.get('folder') or ''
    if not repo:
        return jsonify({'error': 'missing repo or folder'}), 400

    try:
        db.delete_repo(repo)
        return jsonify({
            'ok': True,
            'repo': repo,
        })
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@app.route('/api/chat', methods=['POST'])
def chat():
    data = request.get_json() or {}
    repo = data.get('repo')
    message = data.get('message') or data.get('query') or ''
    if not repo or not message:
        return jsonify({'error': 'missing repo or message'}), 400

    try:
        # provide both a user-friendly answer and the detailed explanation
        explanation = retriever.explain_query(message, repo, top_k=5)

        # build a short textual answer summarizing top candidates
        finals = explanation.get('final', [])
        if not finals:
            answer = 'No candidates found.'
        else:
            lines = []
            for idx, c in enumerate(finals, start=1):
                file_path = str(c.get('file') or '')
                file_name = os.path.basename(file_path) if file_path else ''
                score = c.get('rerank_score', c.get('score'))
                score_text = f"{float(score):.6f}" if score is not None else 'n/a'
                lines.append(f"{idx}. {file_name} | {file_path} | score={score_text}")
            answer = 'Top candidates:\n' + '\n'.join(lines)

        resp = {'answer': answer, 'explanation': explanation}
        # allow CORS for local dev (frontend vite)
        r = jsonify(resp)
        r.headers['Access-Control-Allow-Origin'] = '*'
        return r
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


if __name__ == '__main__':
    # run local dev server
    app.run(host='0.0.0.0', port=8000, debug=False, use_reloader=False)
