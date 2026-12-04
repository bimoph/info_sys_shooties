"""Standalone CPU worker. No Django, remote API or filesystem uploads."""
import base64
import json
import sys
from rapidocr_onnxruntime import RapidOCR

if __name__ == '__main__':
    model = RapidOCR(intra_op_num_threads=3, inter_op_num_threads=1, text_score=0.2)
    result = []
    for encoded in json.load(sys.stdin):
        rows, _ = model(base64.b64decode(encoded))
        result.append([[round(min(p[0] for p in box)),round(sum(p[1] for p in box)/4),
                        round(max(p[1] for p in box)-min(p[1] for p in box)),text,round(float(score),2)]
                       for box,text,score in rows or []])
    print(json.dumps(result))
