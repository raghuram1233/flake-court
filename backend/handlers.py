"""AWS Lambda entry points.

api       HTTP API (API Gateway) routes
run_test  one test run under one condition (Step Functions Map runs 100 of these)
analyze   works out the cause once all runs are in
fix       Strands agent on Bedrock suggests a fix, then reruns with it applied
"""

import json
import os

import boto3

from flakecourt import runner, service
from flakecourt.store import AwsStore

store = AwsStore()
sfn = boto3.client("stepfunctions")
lam = boto3.client("lambda")


def launch(run_id: str, conds: list[dict]):
    sfn.start_execution(
        stateMachineArn=os.environ["STATE_MACHINE_ARN"],
        name=run_id,
        input=json.dumps({"run_id": run_id, "items": conds,
                          "max_concurrency": int(os.environ.get("MAX_PARALLEL", "8"))}),
    )


def _resp(code: int, body) -> dict:
    return {"statusCode": code, "headers": {"content-type": "application/json"}, "body": json.dumps(body)}


def api(event, context):
    route = event.get("routeKey", "")
    params = event.get("pathParameters") or {}
    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _resp(400, {"error": "invalid JSON"})
    try:
        if route == "GET /projects":
            return _resp(200, runner.list_projects())
        if route == "POST /runs":
            meta = service.start_run(store, launch, body.get("project", ""), body.get("target", "tests"),
                                     n=body.get("n", 100))
            return _resp(201, {"run_id": meta["run_id"]})
        if route == "GET /runs/{id}":
            run = service.get_run(store, params["id"])
            return _resp(200, run) if run else _resp(404, {"error": "not found"})
        if route == "POST /runs/{id}/fix":
            meta = store.get_meta(params["id"])
            if not meta:
                return _resp(404, {"error": "not found"})
            if meta.get("fix_status") == "working":
                return _resp(409, {"error": "already fixing"})
            store.update_run(params["id"], fix_status="working", fix_error=None)
            lam.invoke(FunctionName=os.environ["FIX_FUNCTION_NAME"], InvocationType="Event",
                       Payload=json.dumps({"run_id": params["id"]}))
            return _resp(202, {"fix_status": "working"})
    except ValueError as e:
        return _resp(400, {"error": str(e)})
    return _resp(404, {"error": "no such route"})


def run_test(event, context):
    return service.execute_one(store, event["run_id"], event["index"], event["condition"])


def analyze(event, context):
    a = service.finish(store, event["run_id"])
    return {"run_id": event["run_id"], "failed": a["failed"]}


def fix(event, context):
    service.do_fix(store, launch, event["run_id"])
