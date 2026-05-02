# =========================================================
# run.py
# ADMIN / REPORTING ROUTES ONLY
# No login, no chat, no GraphRAG, no user frontend
# =========================================================

import os
import uvicorn

from fastapi import FastAPI, Request, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware

from SQL.update import *


# =========================================================
# 0. APP SETUP
# =========================================================

app = FastAPI(title="Admin Reporting Server")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

ADMIN_PASSWORD = "IONOS"


# =========================================================
# 1. INIT DB
# =========================================================

initialize_all()


# =========================================================
# 2. HEALTH CHECK
# =========================================================

@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": "Admin Reporting Server"
    }


# =========================================================
# 3. ADMIN UI
# =========================================================

@app.get("/", response_class=HTMLResponse)
@app.get("/admin", response_class=HTMLResponse)
def admin_ui():
    js_path = os.path.join("SQL", "admin.js")

    if not os.path.exists(js_path):
        raise HTTPException(status_code=404, detail="SQL/admin.js not found")

    with open(js_path, "r", encoding="utf-8") as f:
        admin_html = f.read()

    return admin_html


# =========================================================
# 4. REPORTING AUTH / INIT
# =========================================================

@app.post("/reporting/auth")
def reporting_auth(password: str):
    if password != ADMIN_PASSWORD:
        raise HTTPException(status_code=403, detail="Invalid admin password")

    return {"status": "ok"}


@app.get("/reporting/init")
def init_db():
    initialize_all()
    return {"status": "initialized"}


# =========================================================
# 5. CONVERSATION ROUTES
# =========================================================

@app.get("/reporting/conversations")
def conversations(order_time: bool = True, order_rating: bool = False):
    return get_all_conversations(order_time, order_rating)


@app.get("/reporting/conversation/{conversation_id}")
def conversation(conversation_id: int):
    return get_turns(conversation_id)


@app.get("/reporting/filter")
def filter_conv(
    username: str = "",
    order_time: bool = True,
    order_rating: bool = False
):
    username = str(username).strip()

    if username == "":
        return get_all_conversations(order_time, order_rating)

    result = filter_user(username, order_time, order_rating)

    if not result:
        return get_all_conversations(order_time, order_rating)

    return result


@app.post("/reporting/add_conversation_full")
async def add_conversation_full(request: Request):
    data = await request.json()

    cid = int(data["conversation_id"])
    uid = int(data["user_id"])
    username = data.get("username", f"user_{uid}")

    print("Ensuring user exists:", uid, username)

    ensure_user_exists(uid, username)

    existing = execute_sql(
        """
        SELECT Conversation_id
        FROM Conversation
        WHERE Conversation_id = %s
        """,
        (cid,),
        fetch=True
    )

    if existing:
        raise HTTPException(status_code=400, detail="Conversation already exists")

    execute_sql(
        """
        INSERT INTO Conversation (Conversation_id, User_id)
        VALUES (%s, %s)
        """,
        (cid, uid)
    )

    return {"status": "added"}


@app.post("/reporting/update_conversation")
async def update_conversation_api(request: Request):
    data = await request.json()

    cid = int(data["conversation_id"])
    uid = int(data["user_id"])
    username = data.get("username", f"user_{uid}")

    ensure_user_exists(uid, username)
    update_conversation_full(cid, uid)

    return {"status": "updated"}


@app.post("/reporting/delete_conversation")
async def delete_conversation(request: Request):
    data = await request.json()

    cid = int(data["conversation_id"])

    delete_conversation_full(cid)

    return {"status": "deleted"}


# =========================================================
# 6. TURN ROUTES
# =========================================================

@app.post("/reporting/add_turn")
async def add_turn_api(request: Request):
    data = await request.json()

    conversation_id = int(data["conversation_id"])
    question = data.get("question", "")
    answer = data.get("answer", "")
    rating = int(data.get("rating", 0))

    turn_id = insert_turn_auto(
        conversation_id,
        question,
        answer,
        rating
    )

    return {
        "status": "turn added",
        "turn_id": turn_id
    }


@app.post("/reporting/update_turn")
async def update_turn_api(request: Request):
    data = await request.json()

    turn_id = int(data["turn_id"])
    conversation_id = int(data["conversation_id"])

    update_turn_metadata(
        turn_id=turn_id,
        conversation_id=conversation_id,
        question=data.get("question"),
        answer=data.get("answer"),
        rating=data.get("rating"),
        time_value=data.get("time")
    )

    return {"status": "updated"}


# Optional direct turn delete route.
# Your admin.js may use /reporting/delete_row instead, but this is useful.
@app.post("/reporting/delete_turn")
async def delete_turn(request: Request):
    data = await request.json()

    conversation_id = int(data["conversation_id"])
    turn_id = int(data["turn_id"])

    delete_turn_full(conversation_id, turn_id)

    return {"status": "deleted"}


@app.get("/reporting/conversation_ratings/{conversation_id}")
async def get_conversation_ratings(conversation_id: int):
    rows = execute_sql(
        """
        SELECT Turn_id, rating
        FROM Turn
        WHERE Conversation_id = %s
        """,
        (conversation_id,),
        fetch=True
    )

    return rows


# =========================================================
# 7. DOCUMENT ROUTES
# =========================================================

@app.get("/reporting/documents/{conversation_id}/{turn_id}")
def documents(conversation_id: int, turn_id: int):
    return get_documents(turn_id, conversation_id)


@app.get("/reporting/all_documents")
def all_documents(keyword: str = "", order_by_rating: bool = True):
    return get_all_documents(
        order_by_rating=order_by_rating,
        keyword=keyword
    )


@app.post("/reporting/add_document_to_turn")
async def add_document_to_turn_api(request: Request):
    data = await request.json()

    conversation_id = int(data["conversation_id"])
    turn_id = int(data["turn_id"])
    text_value = data.get("text", "")

    if not str(text_value).strip():
        raise HTTPException(status_code=400, detail="Document text cannot be blank")

    document_id = attach_document_to_turn(
        conversation_id,
        turn_id,
        text_value
    )

    return {
        "status": "document added",
        "document_id": document_id
    }


@app.post("/reporting/upload_document_to_turn")
async def upload_document_to_turn(
    file: UploadFile = File(...),
    conversation_id: int = 0,
    turn_id: int = 0
):
    content = await file.read()
    text = content.decode("utf-8", errors="ignore")

    if not text.strip():
        raise HTTPException(status_code=400, detail="Uploaded document is empty")

    document_id = attach_document_to_turn(
        conversation_id,
        turn_id,
        text
    )

    return {
        "status": "uploaded",
        "document_id": document_id
    }


@app.post("/reporting/upload_document")
async def upload_document(file: UploadFile = File(...)):
    content = await file.read()
    text = content.decode("utf-8", errors="ignore")

    if not text.strip():
        raise HTTPException(status_code=400, detail="Uploaded document is empty")

    doc_id = insert_document_text(text)

    return {
        "status": "uploaded",
        "document_id": doc_id
    }


@app.post("/reporting/attach_existing_document")
async def attach_existing_doc(request: Request):
    data = await request.json()

    execute_sql(
        """
        INSERT INTO Retrieval (Turn_id, Conversation_id, Document_id)
        VALUES (%s, %s, %s)
        """,
        (
            int(data["turn_id"]),
            int(data["conversation_id"]),
            int(data["document_id"])
        )
    )

    return {"status": "attached"}


# =========================================================
# 8. RAW SQL ROUTE
# =========================================================

@app.post("/reporting/run_sql")
async def run_sql_api(request: Request):
    data = await request.json()

    query = data.get("query", "")
    params = data.get("params", [])

    if not query.strip():
        raise HTTPException(status_code=400, detail="Query is required")

    blocked_reason = is_blocked_raw_delete(query)

    if blocked_reason:
        raise HTTPException(status_code=400, detail=blocked_reason)

    result = execute_sql(
        query,
        tuple(params),
        fetch=True
    )

    return {
        "status": "ok",
        "result": result
    }


# =========================================================
# 9. TABLE VIEW ROUTE
# =========================================================

@app.get("/reporting/table/{table_name}")
def get_table_api(table_name: str):
    allowed = {
        "User",
        "Conversation",
        "Turn",
        "Document",
        "Retrieval",
        "Vote"
    }

    if table_name not in allowed:
        raise HTTPException(status_code=400, detail="Invalid table")

    rows = execute_sql(
        f"SELECT * FROM {table_name} LIMIT 1000",
        fetch=True
    )

    return rows


# =========================================================
# 10. SAFE DELETE ROW ROUTE
# =========================================================

@app.post("/reporting/delete_row")
async def delete_row(request: Request):
    data = await request.json()

    table = data.get("table")
    where = data.get("where") or {}
    force = bool(data.get("force", False))

    if not table or not where:
        raise HTTPException(status_code=400, detail="Missing table or where")

    if table == "Vote":
        delete_vote_safe(
            conversation_id=int(where["Conversation_id"]),
            turn_id=int(where["Turn_id"]),
            user_id=int(where["User_id"])
        )
        return {"status": "deleted"}

    if table == "Retrieval":
        delete_retrieval_link(
            conversation_id=int(where["Conversation_id"]),
            turn_id=int(where["Turn_id"]),
            document_id=int(where["Document_id"])
        )
        return {"status": "deleted"}

    if table == "Turn":
        delete_turn_full(
            conversation_id=int(where["Conversation_id"]),
            turn_id=int(where["Turn_id"])
        )
        return {"status": "deleted"}

    if table == "Conversation":
        delete_conversation_full(
            conversation_id=int(where["Conversation_id"])
        )
        return {"status": "deleted"}

    if table == "Document":
        delete_document_safe(
            document_id=int(where["Document_id"]),
            force=force
        )
        return {"status": "deleted"}

    if table == "User":
        delete_user_full(
            user_id=int(where["User_id"])
        )
        return {"status": "deleted"}

    raise HTTPException(status_code=400, detail="Unsupported table")


# =========================================================
# 11. SAFE UPDATE ROW ROUTE
# =========================================================

@app.post("/reporting/update_row")
async def update_row(request: Request):
    data = await request.json()

    table = data.get("table")
    updates = data.get("updates")
    where = data.get("where")

    allowed_tables = {
        "User",
        "Conversation",
        "Turn",
        "Document",
        "Retrieval",
        "Vote"
    }

    allowed_columns = {
        "User": {"User_id", "Username"},
        "Conversation": {"Conversation_id", "User_id"},
        "Turn": {"Turn_id", "Conversation_id", "question", "answer", "rating", "time"},
        "Document": {"Document_id", "text"},
        "Retrieval": {"Turn_id", "Conversation_id", "Document_id"},
        "Vote": {"Turn_id", "Conversation_id", "User_id", "vote"},
    }

    if table not in allowed_tables:
        raise HTTPException(status_code=400, detail="Invalid table")

    if not updates or not where:
        raise HTTPException(status_code=400, detail="Missing updates or where")

    for col in updates:
        if col not in allowed_columns[table]:
            raise HTTPException(status_code=400, detail=f"Invalid update column: {col}")

    for col in where:
        if col not in allowed_columns[table]:
            raise HTTPException(status_code=400, detail=f"Invalid where column: {col}")

    set_clause = ", ".join([f"{k} = %s" for k in updates])
    where_clause = " AND ".join([f"{k} = %s" for k in where])

    params = list(updates.values()) + list(where.values())

    query = f"""
        UPDATE {table}
        SET {set_clause}
        WHERE {where_clause}
    """

    execute_sql(query, tuple(params))

    return {"status": "updated"}


# =========================================================
# 12. START SERVER
# =========================================================

if __name__ == "__main__":
    print("Starting Admin Reporting Server at http://0.0.0.0:8000/admin")
    uvicorn.run(app, host="0.0.0.0", port=8000)
