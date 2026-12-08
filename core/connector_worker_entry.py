"""Fixed worker entrypoint; no dynamic connector imports or network operations."""
import json
import sys

def main() -> int:
    try:
        payload=json.load(sys.stdin)
        if not isinstance(payload,dict) or payload.get("action")!="health": return 2
        json.dump({"status":"ok","worker":"ultron-builtin-v1"},sys.stdout)
        return 0
    except (ValueError,TypeError): return 2

if __name__=="__main__": raise SystemExit(main())
