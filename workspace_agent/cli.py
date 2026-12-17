"""CLI entry point: python -m workspace_agent.cli [once|run|status]."""
from __future__ import annotations
import argparse, json, logging
from .config import Settings
from .runner import run_once, run_forever
from .store import ResearchStore

def main() -> None:
    parser=argparse.ArgumentParser(description="ELIA FOREX RESEARCH AGENT (research-only)")
    parser.add_argument("command",choices=("once","run","status"),nargs="?",default="once")
    args=parser.parse_args()
    settings=Settings()
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    if args.command=="run":
        run_forever(settings)
    elif args.command=="status":
        print(json.dumps(ResearchStore(settings.database_path).summary(),ensure_ascii=False,indent=2))
    else:
        print(json.dumps(run_once(settings),ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
