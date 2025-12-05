import json
import os
import sys
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from app.crawler import BaiduCrawler

def to_cn(item):
    return {
        "原始URL": item.get("original_url", "") or "",
        "封面": item.get("cover", "") or "",
        "来源": item.get("source", "") or "",
        "标题": item.get("title", "") or "",
        "概要": item.get("summary", "") or "",
    }

if __name__ == "__main__":
    c = BaiduCrawler()
    data = c.fetch_data("成都", max_count=30, apply_clean=False)
    out_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'crawler_output_raw.txt'))
    with open(out_path, 'w', encoding='utf-8') as f:
        for d in data:
            f.write(json.dumps(to_cn(d), ensure_ascii=False) + "\n")
