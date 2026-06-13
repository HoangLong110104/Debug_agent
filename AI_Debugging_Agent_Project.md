# AI Debugging Agent using RAG and Local LLM

## 1. Giới thiệu dự án

Đây là hệ thống AI Debugging Agent hỗ trợ:
- phân tích bug
- đọc source code
- semantic code search
- reasoning lỗi
- gợi ý sửa code bằng AI

Hệ thống hoạt động theo kiến trúc:
- RAG (Retrieval Augmented Generation)
- Hybrid Search
- Local LLM
- AI Agent Workflow

Mục tiêu:
- xây dựng AI agent hỗ trợ debug source code
- chạy local bằng Ollama
- theo dõi token usage khi xử lý issue
- hỗ trợ mở rộng thành autonomous debugging system

---

# 2. Chức năng chính

## Giao diện test
- nhập issue / bug
- chat với debugging agent
- xem source code retrieve được
- xem reasoning của agent
- xem token usage
- xem thời gian xử lý

---

# 3. Kiến trúc hệ thống

```text
Frontend UI
     ↓
FastAPI Backend
     ↓
Agent Controller
     ├── Planner
     ├── Retrieval
     ├── Tool Calling
     ├── Memory
     └── LLM Reasoning
     ↓
Hybrid Search
     ├── FAISS
     └── BM25
     ↓
Reranker
     ↓
Qwen / Ollama
     ↓
Debug Result
```

---

# 4. Công nghệ sử dụng

| Thành phần | Công nghệ |
|---|---|
| Backend | FastAPI |
| Frontend | React |
| Database | PostgreSQL |
| Vector Search | FAISS |
| Keyword Search | BM25 |
| Embedding Model | BAAI/bge-small-en |
| LLM | Qwen2.5 |
| LLM Runtime | Ollama |
| Agent Framework | LangChain |
| Deployment | Docker |

---

# 5. Workflow hệ thống

## Bước 1 — User nhập issue

Ví dụ:

```text
Login API returns 500 when password is empty
```

---

## Bước 2 — Planner phân tích issue

Agent sẽ:
- xác định module liên quan
- sinh retrieval query
- quyết định cần đọc file nào

---

## Bước 3 — Hybrid Retrieval

### Vector Search
Dùng embedding để:
- tìm source code liên quan theo ngữ nghĩa

### BM25 Search
Dùng keyword search để:
- tìm exact symbol
- exception
- class/function name

---

## Bước 4 — Reranking

Các chunk retrieve được sẽ:
- rerank theo độ liên quan
- chọn top context tốt nhất

---

## Bước 5 — LLM Reasoning

LLM sẽ:
- đọc issue
- đọc source code
- phân tích nguyên nhân lỗi
- đề xuất hướng sửa

---

## Bước 6 — Tool Calling

Agent có thể:
- đọc file
- grep source code
- chạy terminal command
- chạy test

Ví dụ:

```bash
grep -r "login"
pytest
```

---

## Bước 7 — Trả kết quả

Hệ thống trả:
- nguyên nhân bug
- file liên quan
- đoạn code nghi ngờ
- hướng sửa

---

# 6. Theo dõi Token Usage

## Mục tiêu

Hệ thống sẽ theo dõi:
- input tokens
- output tokens
- tổng token
- estimated cost
- thời gian xử lý

---

# 7. Cách tính token

## Input Token

Bao gồm:
- issue user nhập
- retrieved source code
- system prompt
- memory/history

---

## Output Token

Bao gồm:
- reasoning
- debug explanation
- suggested fix

---

# 8. Ví dụ token usage

| Thành phần | Tokens |
|---|---|
| User issue | 30 |
| Retrieved code | 2500 |
| System prompt | 500 |
| Agent reasoning | 700 |
| Final response | 400 |
| Total | ~4130 |

---

# 9. Token Usage Flow

```text
Issue
   ↓
Retrieve code
   ↓
Build prompt
   ↓
LLM generate
   ↓
Count tokens
   ↓
Store statistics
```

---

# 10. Theo dõi token bằng Ollama

Ví dụ response từ Ollama:

```json
{
  "prompt_eval_count": 3200,
  "eval_count": 700
}
```

Trong đó:

| Field | Ý nghĩa |
|---|---|
| prompt_eval_count | input tokens |
| eval_count | output tokens |

---

# 11. Database Design

## chat_history

| Field | Type |
|---|---|
| id | UUID |
| issue | TEXT |
| response | TEXT |
| input_tokens | INT |
| output_tokens | INT |
| total_tokens | INT |
| response_time | FLOAT |
| created_at | TIMESTAMP |

---

# 12. Hybrid Search Architecture

```text
Source Code
     ↓
Chunking
     ↓
Embedding
     ↓
FAISS Index

Source Code
     ↓
Keyword Index
     ↓
BM25

FAISS + BM25
     ↓
Merge Result
     ↓
Reranker
```

---

# 13. Cấu trúc thư mục

```text
project/
│
├── backend/
│   ├── agents/
│   ├── rag/
│   ├── api/
│   ├── tools/
│   ├── database/
│   └── services/
│
├── frontend/
│
├── vector_store/
│
├── embeddings/
│
└── tests/
```

---

# 14. Các thành phần AI

## Embedding Model
- BAAI/bge-small-en

## LLM
- Qwen2.5
- chạy local bằng Ollama

## Reranker
- BAAI/bge-reranker-base

---

# 15. Ưu điểm hệ thống

- chạy local
- semantic code search
- hybrid retrieval
- token tracking
- hỗ trợ debugging source code
- dễ mở rộng thành AI coding agent

---

# 16. Hạn chế

- reasoning của local LLM còn hạn chế
- retrieval có thể sai context
- repo lớn sẽ tăng token usage
- tốc độ chậm trên máy RAM thấp

---

# 17. Hướng phát triển

- autonomous debugging
- automatic code patching
- retry loop
- multi-agent workflow
- GitHub integration
- Docker sandbox execution
- CI/CD integration

---

# 18. Kết luận

Hệ thống AI Debugging Agent sử dụng:
- RAG
- Hybrid Search
- Local LLM
- AI Agent Workflow

để hỗ trợ:
- phân tích lỗi
- semantic code search
- debugging source code
- theo dõi token usage khi xử lý issue

Hệ thống có khả năng mở rộng thành:
- AI coding assistant
- autonomous software engineer
- intelligent debugging platform
trong tương lai.
