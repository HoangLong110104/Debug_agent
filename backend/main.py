import os
from git import Repo
import streamlit as st

from ingestion import load_repo, insert_chunks
from parser import normalize_error
from retriever import retrieve
from llm import analyze

from db import delete_repo as db_delete_repo

def delete_repo_data(repo_name):
    db_delete_repo(repo_name)

def clone_repo(url, path="repo"):
    if not os.path.exists(path):
        Repo.clone_from(url, path)
    return path


def ingest(repo_name, repo_input):
    if repo_input.startswith("http"):
        folder = clone_repo(repo_input)
    else:
        folder = repo_input

    chunks = load_repo(folder)
    insert_chunks(chunks, repo_name)


def debug(repo_name, error):
    parsed, clean = normalize_error(error)
    candidates = retrieve(clean, parsed, repo_name)
    return analyze(clean, candidates), candidates


def ingest_safe(repo_name, repo_input):
    try:
        ingest(repo_name, repo_input)
        return None
    except Exception as exc:
        return str(exc)


def debug_safe(repo_name, error):
    try:
        return debug(repo_name, error), None
    except Exception as exc:
        return None, str(exc)