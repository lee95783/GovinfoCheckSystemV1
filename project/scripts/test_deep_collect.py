import json
import time
import requests
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from project.app import create_app
from project.app.models import db, CollectedItem


def ensure_item(url: str, source: str, title: str = "测试") -> int:
    app = create_app()
    with app.app_context():
        it = CollectedItem(title=title, source=source, original_url=url, keyword="测试")
        db.session.add(it)
        db.session.commit()
        return it.id


def login_and_collect(item_id: int):
    base = "http://127.0.0.1:5000"
    s = requests.Session()
    s.get(f"{base}/login")
    s.post(f"{base}/login", data={"username": "admin", "password": "123456", "remember": "on"}, allow_redirects=True)

    r = s.post(f"{base}/admin/warehouse/deep_collect", json={"ids": [item_id]})
    print("deep_collect:", r.status_code, r.text)

    g = s.get(f"{base}/admin/warehouse/get/{item_id}")
    print("warehouse_get:", g.status_code, g.text[:500])


def main():
    xin_url = "https://sc.news.cn/20251129/5c5b60921dab47d09d9558cdaad7c535/c.html"
    bjh_url = "https://baijiahao.baidu.com/s?id=1850645272198447330&wfr=spider&for=pc"
    # 先测试百家号（红星新闻）
    item_id = ensure_item(bjh_url, source="红星新闻", title="测试-红星新闻")
    print("created item id:", item_id)
    # 等待服务热更新（若刚启动）
    time.sleep(0.5)
    login_and_collect(item_id)


if __name__ == "__main__":
    main()
