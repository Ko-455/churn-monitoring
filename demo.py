"""Воспроизвести цикл inactive → pending → firing → inactive на локальном Prometheus."""
from pathlib import Path
import argparse
import json
from alertcheck import test_alert

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin",required=True,help="Каталог с prometheus и promtool")
    args=parser.parse_args()
    folder=Path(__file__).resolve().parent
    recorded=json.loads((folder/"proof.json").read_text(encoding="utf8"))
    events=test_alert(args.bin,folder,**recorded["params"])
    assert [e["state"] for e in events]==["inactive","pending","firing","inactive"]
    for e in events:
        print(f'{e["seconds"]:5.2f} s  {e["stage"]:20}  F1={e["f1"]:.4f}  {e["state"]}')
