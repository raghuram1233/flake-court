"""Where runs and results live: in memory locally, DynamoDB + S3 on AWS.

DynamoDB layout (one table): pk = run_id, sk = "META" for the run, or
"R#007" for the result of run index 7. Values are stored as JSON strings
so floats need no Decimal handling. Full logs go to S3.
"""

import json
import os
import threading


class MemoryStore:
    def __init__(self):
        self._runs: dict[str, dict] = {}
        self._results: dict[str, dict[int, dict]] = {}
        self._lock = threading.Lock()

    def create_run(self, meta: dict):
        with self._lock:
            self._runs[meta["run_id"]] = dict(meta)
            self._results[meta["run_id"]] = {}

    def update_run(self, run_id: str, **fields):
        with self._lock:
            self._runs[run_id].update(fields)

    def get_meta(self, run_id: str) -> dict | None:
        with self._lock:
            m = self._runs.get(run_id)
            return dict(m) if m else None

    def put_result(self, run_id: str, result: dict, full_log: str):
        with self._lock:
            self._results[run_id][result["index"]] = result

    def get_results(self, run_id: str) -> list[dict]:
        with self._lock:
            return [r for _, r in sorted(self._results.get(run_id, {}).items())]


class AwsStore:
    def __init__(self, table_name: str | None = None, bucket: str | None = None):
        import boto3

        self.table = boto3.resource("dynamodb").Table(table_name or os.environ["TABLE_NAME"])
        self.s3 = boto3.client("s3")
        self.bucket = bucket or os.environ["BUCKET_NAME"]

    @staticmethod
    def _enc(d: dict) -> dict:
        return {k: json.dumps(v) for k, v in d.items()}

    @staticmethod
    def _dec(item: dict) -> dict:
        return {k: json.loads(v) for k, v in item.items() if k not in ("pk", "sk")}

    def create_run(self, meta: dict):
        self.table.put_item(Item={"pk": meta["run_id"], "sk": "META", **self._enc(meta)})

    def update_run(self, run_id: str, **fields):
        names = {f"#f{i}": k for i, k in enumerate(fields)}
        values = {f":v{i}": json.dumps(v) for i, v in enumerate(fields.values())}
        self.table.update_item(
            Key={"pk": run_id, "sk": "META"},
            UpdateExpression="SET " + ", ".join(f"#f{i} = :v{i}" for i in range(len(fields))),
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )

    def get_meta(self, run_id: str) -> dict | None:
        item = self.table.get_item(Key={"pk": run_id, "sk": "META"}, ConsistentRead=True).get("Item")
        return self._dec(item) if item else None

    def put_result(self, run_id: str, result: dict, full_log: str):
        key = f"logs/{run_id}/{result['index']:03d}.txt"
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=full_log.encode(), ContentType="text/plain")
        self.table.put_item(
            Item={"pk": run_id, "sk": f"R#{result['index']:03d}", **self._enc({**result, "log_key": key})}
        )

    def get_results(self, run_id: str) -> list[dict]:
        from boto3.dynamodb.conditions import Key

        items, kwargs = [], {
            "KeyConditionExpression": Key("pk").eq(run_id) & Key("sk").begins_with("R#"),
            "ConsistentRead": True,
        }
        while True:
            page = self.table.query(**kwargs)
            items += page["Items"]
            if "LastEvaluatedKey" not in page:
                break
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        return [self._dec(i) for i in sorted(items, key=lambda i: i["sk"])]
