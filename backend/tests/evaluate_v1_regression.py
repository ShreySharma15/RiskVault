"""Rerun V1 evaluation without replacing its preserved baseline report."""
import json
from pathlib import Path
from .evaluate import evaluate

if __name__=='__main__':
    result=evaluate()
    target=Path(__file__).resolve().parents[2]/'reports/v1_regression_v2.json'
    target.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result['metrics'],indent=2))
    assert not result['audit']['discrepancies']
    assert result['metrics']['fp']==result['metrics']['fn']==0
