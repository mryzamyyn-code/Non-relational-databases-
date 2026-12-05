"""Этап 3. Диагностика MongoDB: ping, serverStatus, explain до/после индекса."""
import json
import sys
from datetime import datetime, timezone

from pymongo import ASCENDING, MongoClient
from pymongo.errors import OperationFailure, PyMongoError

import config

SAMPLE_GROUP_ID = 25


def collect_stages(plan, out=None):
    """Собирает названия стадий плана (COLLSCAN, IXSCAN, FETCH ...)."""
    out = [] if out is None else out
    if isinstance(plan, dict):
        if "stage" in plan:
            out.append(plan["stage"])
        for key in ("queryPlan", "inputStage", "inputStages", "winningPlan"):
            if key in plan:
                collect_stages(plan[key], out)
    elif isinstance(plan, list):
        for p in plan:
            collect_stages(p, out)
    return out


def explain(coll, query):
    ex = coll.find(query).explain()
    st = ex.get("executionStats", {})
    stages = collect_stages(ex.get("queryPlanner", {}).get("winningPlan", {}))
    return {
        "stages": stages,
        "nReturned": st.get("nReturned"),
        "totalDocsExamined": st.get("totalDocsExamined"),
        "totalKeysExamined": st.get("totalKeysExamined"),
        "executionTimeMillis": st.get("executionTimeMillis"),
    }


def server_status(client):
    try:
        ss = client.admin.command("serverStatus")
    except OperationFailure as exc:
        return {"available": False, "reason": str(exc)}
    conn = ss.get("connections", {})
    mem = ss.get("mem", {})
    return {
        "available": True,
        "version": ss.get("version"),
        "uptime_s": ss.get("uptime"),
        "connections": {k: conn.get(k) for k in ("current", "available", "totalCreated")},
        "opcounters": {k: int(v) for k, v in ss.get("opcounters", {}).items()},
        "mem_mb": {k: mem.get(k) for k in ("resident", "virtual")},
    }


def main():
    client = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=3000)
    try:
        ping = client.admin.command("ping")
    except PyMongoError as exc:
        sys.exit(f"Нет подключения к MongoDB: {exc}")

    coll = client[config.DB_NAME][config.COLLECTION]
    if coll.count_documents({"source": config.SOURCE}) == 0:
        sys.exit("Нет учебных данных — сначала запустите: python monitor.py")

    query = {"source": config.SOURCE, config.KEY_FIELD: SAMPLE_GROUP_ID}
    status = server_status(client)

    if config.INDEX_NAME in coll.index_information():
        coll.drop_index(config.INDEX_NAME)
    before = explain(coll, query)
    coll.create_index([("source", ASCENDING), (config.KEY_FIELD, ASCENDING)],
                      name=config.INDEX_NAME)
    after = explain(coll, query)

    result = {
        "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ping_ok": ping.get("ok") == 1,
        "server_status": status,
        "documents": coll.count_documents({"source": config.SOURCE}),
        "query": {"source": config.SOURCE, config.KEY_FIELD: SAMPLE_GROUP_ID},
        "explain_before_index": before,
        "explain_after_index": after,
        "indexes": list(coll.index_information().keys()),
    }
    config.DIAG_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2,
                                           default=str), encoding="utf-8")

    print("ping:", "ok" if result["ping_ok"] else "fail")
    if status["available"]:
        print("connections:", status["connections"])
        print("opcounters:", status["opcounters"])
    else:
        print("serverStatus недоступен:", status["reason"])
    for name, ex in (("ДО индекса", before), ("ПОСЛЕ индекса", after)):
        print(f"{name}: план {' -> '.join(reversed(ex['stages']))}, "
              f"docsExamined={ex['totalDocsExamined']}, keysExamined={ex['totalKeysExamined']}, "
              f"nReturned={ex['nReturned']}, {ex['executionTimeMillis']} мс")
    print(f"Сохранено: {config.DIAG_JSON.name}")
    client.close()


if __name__ == "__main__":
    main()
    