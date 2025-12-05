from flask import Blueprint, render_template, request, flash, redirect, url_for, jsonify
import requests
from flask_login import login_required, current_user
from functools import wraps
from .models import User, Role, SystemSetting, db, CollectedItem, CollectRule, WarehouseDetail, AiEngine
from .crawler import BaiduCrawler, XinhuaCrawler
from bs4 import BeautifulSoup
import json
import re
import re
import threading
import time
import uuid
from urllib.parse import urlparse
from urllib.parse import urlparse

JOBS = {}

bp = Blueprint('admin', __name__, url_prefix='/admin')

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            accept = (request.headers.get('Accept') or '').lower()
            content_type = (request.headers.get('Content-Type') or '').lower()
            if ('application/json' in accept) or content_type.startswith('application/json'):
                return jsonify({'error': 'forbidden'}), 403
            flash('您没有权限访问该页面')
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return decorated_function

def _normalize_request_headers(raw):
    s = (raw or '')
    s = s.replace('\r\n', '\n').replace('\r', '\n')
    lines = [line.rstrip() for line in s.split('\n')]
    result = {}
    current_key = None
    current_val_parts = []

    def _strip_backticks(text):
        text = text.strip()
        text = re.sub(r'^\s*`+\s*', '', text)
        text = re.sub(r'\s*`+\s*$', '', text)
        return text.strip()

    def flush():
        nonlocal current_key, current_val_parts
        if current_key:
            val = ' '.join([p.strip() for p in current_val_parts if p is not None and p.strip()])
            val = _strip_backticks(val)
            result[current_key] = val
            current_key = None
            current_val_parts = []

    for line in lines:
        if not line.strip():
            continue
        if ':' in line:
            name, val = line.split(':', 1)
            name = name.strip()
            val = val.strip()
            if val == '':
                flush()
                current_key = name
                current_val_parts = []
            else:
                flush()
                val = _strip_backticks(val)
                result[name] = val
        else:
            if current_key:
                current_val_parts.append(line)
    flush()
    return json.dumps(result, ensure_ascii=False, indent=2)

def _xpath_to_css(xp):
    s = (xp or '').strip()
    if not s:
        return ''
    s = s.replace('"', "'")
    s = re.sub(r"\[\s*last\(\)\s*\]", '', s)
    s = re.sub(r"\[\s*\d+\s*\]", '', s)
    s = s.replace('//', ' ')
    s = s.replace('/',' ')
    parts = [p.strip() for p in s.split() if p.strip()]
    sels = []
    for p in parts:
        m_id = re.match(r"\*?@?id\s*=\s*'([^']+)'", p)
        m_cls = re.match(r"([a-zA-Z0-9_-]+)\s*\[@class\s*=\s*'([^']+)'\]", p)
        m_any_id = re.match(r"\*\s*\[@id\s*=\s*'([^']+)'\]", p)
        m_contains_cls = re.match(r"([a-zA-Z0-9_-]+)\s*\[contains\(\@class,\s*'([^']+)'\)\]", p)
        m_contains_id = re.match(r"([a-zA-Z0-9_-]+)\s*\[contains\(\@id,\s*'([^']+)'\)\]", p)
        if m_any_id:
            sels.append('#' + m_any_id.group(1))
            continue
        if m_id:
            sels.append('#' + m_id.group(1))
            continue
        if m_cls:
            tag = m_cls.group(1)
            cls = m_cls.group(2).split()[0]
            sels.append(f"{tag}.{cls}")
            continue
        if m_contains_cls:
            tag = m_contains_cls.group(1)
            cls = m_contains_cls.group(2)
            sels.append(f"{tag}.{cls}")
            continue
        if m_contains_id:
            tag = m_contains_id.group(1)
            i = m_contains_id.group(2)
            sels.append(f"{tag}#{i}")
            continue
        m_tag_id = re.match(r"([a-zA-Z0-9_-]+)\s*\[@id\s*=\s*'([^']+)'\]", p)
        if m_tag_id:
            sels.append(f"{m_tag_id.group(1)}#{m_tag_id.group(2)}")
            continue
        m_tag = re.match(r"^[a-zA-Z0-9_-]+$", p)
        if m_tag:
            sels.append(p)
    return ' '.join(sels).strip()

def _find_rule_for_item(it):
    source_txt = (it.source or '').lower()
    url = (it.original_url or '').strip()
    host = ''
    try:
        if url:
            host = (urlparse(url).netloc or '').lower()
    except Exception:
        host = ''
    rules = CollectRule.query.filter_by(enabled=True).all()
    best = None
    best_score = -1
    for r in rules:
        score = 0
        sn = (r.site_name or '').lower().strip()
        st = (r.site or '').lower().strip()
        if sn and source_txt and sn == source_txt:
            score += 100
        if sn and source_txt and (sn in source_txt or source_txt in sn):
            score += 70
        if host and st and host == st:
            score += 90
        if host and st and (host in st or st in host):
            score += 80
        if st and source_txt and (st in source_txt or source_txt in st):
            score += 60
        if score > best_score:
            best = r
            best_score = score
    return best

@bp.route('/')
@login_required
@admin_required
def index():
    return render_template('admin/index.html')

@bp.route('/users')
@login_required
@admin_required
def users():
    users = User.query.all()
    roles = Role.query.all()
    return render_template('admin/users.html', users=users, roles=roles)

@bp.route('/users/add', methods=['POST'])
@login_required
@admin_required
def add_user():
    username = request.form.get('username')
    password = request.form.get('password')
    role_id = request.form.get('role_id')
    
    if User.query.filter_by(username=username).first():
        flash('用户名已存在')
    else:
        user = User(username=username, role_id=role_id)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash('用户添加成功')
    return redirect(url_for('admin.users'))

@bp.route('/users/delete/<int:id>')
@login_required
@admin_required
def delete_user(id):
    user = User.query.get_or_404(id)
    if user.username == 'admin':
        flash('不能删除超级管理员')
    else:
        db.session.delete(user)
        db.session.commit()
        flash('用户删除成功')
    return redirect(url_for('admin.users'))

@bp.route('/settings', methods=['GET', 'POST'])
@login_required
@admin_required
def settings():
    if request.method == 'POST':
        app_name = request.form.get('app_name')
        
        setting = SystemSetting.query.filter_by(key='app_name').first()
        if not setting:
            setting = SystemSetting(key='app_name')
            db.session.add(setting)
        
        setting.value = app_name
        db.session.commit()
        flash('设置已更新')
        
    app_name = SystemSetting.query.filter_by(key='app_name').first()
    return render_template('admin/settings.html', app_name=app_name.value if app_name else '')

@bp.route('/collect')
@login_required
@admin_required
def collect():
    return render_template('admin/collect.html')

@bp.route('/warehouse')
@login_required
@admin_required
def warehouse():
    return render_template('admin/warehouse.html')

@bp.route('/rules')
@login_required
@admin_required
def rules():
    return render_template('admin/rules.html')

@bp.route('/ai_engines')
@login_required
@admin_required
def ai_engines():
    return render_template('admin/ai_engines.html')

def _run_job(job_id, keyword, max_count=30, max_pages=5, source='baidu'):
    c = BaiduCrawler()
    items = []
    page = 0
    max_count = max(1, int(max_count))
    max_pages = max(1, int(max_pages))
    if source == 'baidu':
        while len(items) < max_count:
            pn = page * 10
            params = {
                "rtt": "1",
                "bsst": "1",
                "cl": "2",
                "tn": "news",
                "rsv_dl": "ns_pc",
                "word": keyword,
                "pn": str(pn)
            }
            try:
                r = requests.get(c.base_url, headers=c.headers, params=params, timeout=10)
                if r.status_code != 200:
                    break
                rs = c.parse_html(r.text)
                if not rs:
                    break
                valid = [x for x in rs if not c._is_dirty_item(x)]
                items.extend(valid)
                JOBS[job_id] = {
                    "running": True,
                    "progress": min(int(len(items) / max_count * 100), 100),
                    "items": items,
                    "keyword": keyword
                }
                if len(rs) < 5:
                    break
            except Exception:
                break
            page += 1
            time.sleep(0.8)
            if page >= max_pages:
                break
        JOBS[job_id] = {
            "running": False,
            "progress": 100,
            "items": items[:max_count],
            "keyword": keyword
        }
    else:
        JOBS[job_id] = {"running": True, "progress": 50, "items": [], "keyword": keyword}
        try:
            crawler = XinhuaCrawler()
            xin_items = crawler.fetch_data(keyword=keyword, max_count=max_count)
            cleaner = BaiduCrawler()
            xin_items = [x for x in xin_items if not cleaner._is_dirty_item(x)]
            JOBS[job_id] = {
                "running": False,
                "progress": 100,
                "items": xin_items,
                "keyword": keyword
            }
        except Exception:
            JOBS[job_id] = {"running": False, "progress": 100, "items": [], "keyword": keyword}

@bp.route('/collect/start', methods=['POST'])
@login_required
@admin_required
def collect_start():
    keyword = request.json.get('keyword', '').strip()
    if not keyword:
        return jsonify({"error": "empty"}), 400
    max_count = request.json.get('max_count', 30)
    max_pages = request.json.get('max_pages', 3)
    source = request.json.get('source', 'baidu')
    job_id = uuid.uuid4().hex
    JOBS[job_id] = {"running": True, "progress": 0, "items": [], "keyword": keyword}
    t = threading.Thread(target=_run_job, args=(job_id, keyword, max_count, max_pages, source), daemon=True)
    t.start()
    return jsonify({"job_id": job_id})

@bp.route('/collect/status/<job_id>')
@login_required
@admin_required
def collect_status(job_id):
    data = JOBS.get(job_id)
    if not data:
        return jsonify({"error": "not_found"}), 404
    return jsonify({
        "running": data.get("running"),
        "progress": data.get("progress", 0),
        "items": data.get("items", [])
    })

@bp.route('/warehouse/list')
@login_required
@admin_required
def warehouse_list():
    q = request.args.get('q', '').strip()
    page = int(request.args.get('page', 1))
    size = int(request.args.get('size', 20))
    query = CollectedItem.query.order_by(CollectedItem.created_at.desc())
    if q:
        like = f"%{q}%"
        query = query.filter((CollectedItem.title.like(like)) | (CollectedItem.source.like(like)))
    total = query.count()
    items = query.offset((page-1)*size).limit(size).all()
    def to_dict(x):
        return {
            'id': x.id,
            'title': x.title,
            'summary': x.summary,
            'cover': x.cover,
            'original_url': x.original_url,
            'source': x.source,
            'keyword': x.keyword,
            'deep_collected': bool(x.deep_collected) or bool(WarehouseDetail.query.filter_by(item_id=x.id).first()),
            'deep_summary': x.deep_summary or '',
            'stored': x.stored,
            'created_at': x.created_at.strftime('%Y-%m-%d %H:%M:%S')
        }
    return jsonify({'total': total, 'items': [to_dict(i) for i in items]})

@bp.route('/warehouse/get/<int:item_id>')
@login_required
@admin_required
def warehouse_get(item_id):
    it = CollectedItem.query.get_or_404(item_id)
    rec = WarehouseDetail.query.filter_by(item_id=it.id).first()
    if not rec:
        return jsonify({
            'deep_collected': False,
            'title': it.title or '',
            'content': ''
        })
    return jsonify({
        'deep_collected': True,
        'title': rec.title or (it.title or ''),
        'content': rec.content or ''
    })

@bp.route('/rules/list')
@login_required
@admin_required
def rules_list():
    q = request.args.get('q', '').strip()
    page = int(request.args.get('page', 1))
    size = int(request.args.get('size', 20))
    query = CollectRule.query.order_by(CollectRule.created_at.desc())
    if q:
        like = f"%{q}%"
        query = query.filter((CollectRule.site.like(like)) | (CollectRule.site_name.like(like)))
    total = query.count()
    items = query.offset((page-1)*size).limit(size).all()
    def to_dict(x):
        return {
            'id': x.id,
            'site_name': x.site_name or '',
            'site': x.site,
            'title_xpath': x.title_xpath or '',
            'content_xpath': x.content_xpath or '',
            'request_headers': x.request_headers or '',
            'enabled': bool(x.enabled),
            'created_at': x.created_at.strftime('%Y-%m-%d %H:%M:%S')
        }
    return jsonify({'total': total, 'items': [to_dict(i) for i in items]})

@bp.route('/ai_engines/list')
@login_required
@admin_required
def ai_engines_list():
    q = request.args.get('q', '').strip()
    page = int(request.args.get('page', 1))
    size = int(request.args.get('size', 20))
    query = AiEngine.query.order_by(AiEngine.created_at.desc())
    if q:
        like = f"%{q}%"
        query = query.filter((AiEngine.provider.like(like)) | (AiEngine.model_name.like(like)) | (AiEngine.api_url.like(like)))
    total = query.count()
    items = query.offset((page-1)*size).limit(size).all()
    def mask(s):
        t = (s or '').strip()
        if len(t) <= 6:
            return '*' * len(t)
        return t[:3] + '***' + t[-3:]
    def to_dict(x):
        return {
            'id': x.id,
            'provider': x.provider,
            'api_url': x.api_url,
            'api_key_mask': mask(x.api_key),
            'model_name': x.model_name or '',
            'enabled': bool(x.enabled),
            'created_at': x.created_at.strftime('%Y-%m-%d %H:%M:%S')
        }
    return jsonify({'total': total, 'items': [to_dict(i) for i in items]})

@bp.route('/rules/add', methods=['POST'])
@login_required
@admin_required
def rules_add():
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    site = (data.get('site') or '').strip()
    if not site:
        return jsonify({'error': 'empty_site'}), 400
    val = data.get('enabled', True)
    enabled_val = (str(val).lower() in ('1','true','yes','on')) if isinstance(val, str) else bool(val)
    obj = CollectRule(
        site_name=(data.get('site_name') or '').strip(),
        site=site,
        title_xpath=(data.get('title_xpath') or '').strip(),
        content_xpath=(data.get('content_xpath') or '').strip(),
        request_headers=_normalize_request_headers(data.get('request_headers')),
        enabled=enabled_val
    )
    db.session.add(obj)
    db.session.commit()
    return jsonify({'ok': True, 'id': obj.id, 'request_headers': obj.request_headers})

@bp.route('/ai_engines/add', methods=['POST'])
@login_required
@admin_required
def ai_engines_add():
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    provider = (data.get('provider') or '').strip()
    api_url = (data.get('api_url') or '').strip()
    if not provider or not api_url:
        return jsonify({'error': 'empty_fields'}), 400
    val = data.get('enabled', True)
    enabled_val = (str(val).lower() in ('1','true','yes','on')) if isinstance(val, str) else bool(val)
    obj = AiEngine(
        provider=provider,
        api_url=api_url,
        api_key=(data.get('api_key') or '').strip(),
        model_name=(data.get('model_name') or '').strip(),
        enabled=enabled_val
    )
    db.session.add(obj)
    db.session.commit()
    return jsonify({'ok': True, 'id': obj.id})

@bp.route('/rules/update/<int:item_id>', methods=['POST'])
@login_required
@admin_required
def rules_update(item_id):
    it = CollectRule.query.get_or_404(item_id)
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    for field in ['site_name','site','title_xpath','content_xpath','request_headers']:
        if field in data:
            if field == 'request_headers':
                setattr(it, field, _normalize_request_headers(data.get(field)))
            else:
                setattr(it, field, (data.get(field) or '').strip())
    if 'enabled' in data:
        val = data.get('enabled')
        it.enabled = (str(val).lower() in ('1','true','yes','on')) if isinstance(val, str) else bool(val)
    db.session.commit()
    return jsonify({'ok': True, 'request_headers': it.request_headers})

@bp.route('/ai_engines/update/<int:item_id>', methods=['POST'])
@login_required
@admin_required
def ai_engines_update(item_id):
    it = AiEngine.query.get_or_404(item_id)
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    for field in ['provider','api_url','api_key','model_name']:
        if field in data:
            setattr(it, field, (data.get(field) or '').strip())
    if 'enabled' in data:
        val = data.get('enabled')
        it.enabled = (str(val).lower() in ('1','true','yes','on')) if isinstance(val, str) else bool(val)
    db.session.commit()
    return jsonify({'ok': True})

@bp.route('/rules/delete/<int:item_id>', methods=['POST'])
@login_required
@admin_required
def rules_delete(item_id):
    it = CollectRule.query.get_or_404(item_id)
    db.session.delete(it)
    db.session.commit()
    return jsonify({'ok': True})

@bp.route('/ai_engines/delete/<int:item_id>', methods=['POST'])
@login_required
@admin_required
def ai_engines_delete(item_id):
    it = AiEngine.query.get_or_404(item_id)
    db.session.delete(it)
    db.session.commit()
    return jsonify({'ok': True})

@bp.route('/ai_engines/test/<int:item_id>', methods=['POST'])
@login_required
@admin_required
def ai_engines_test(item_id):
    it = AiEngine.query.get_or_404(item_id)
    base = (it.api_url or '').strip().rstrip('/')
    if not base:
        return jsonify({'ok': False, 'error': 'empty_api_url'}), 400
    url = base + ('/models' if base.endswith('/v1') else '/v1/models')
    headers = {
        'Accept': 'application/json'
    }
    k = (it.api_key or '').strip()
    if k:
        headers['Authorization'] = 'Bearer ' + k
    try:
        r = requests.get(url, headers=headers, timeout=10, allow_redirects=True)
        code = r.status_code
        txt = r.text or ''
        info = {'status': code}
        try:
            js = r.json()
            info['json'] = js
        except Exception:
            info['text'] = txt[:400]
        ok = 200 <= code < 300
        return jsonify({'ok': ok, 'result': info})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:300]})

@bp.route('/warehouse/update/<int:item_id>', methods=['POST'])
@login_required
@admin_required
def warehouse_update(item_id):
    it = CollectedItem.query.get_or_404(item_id)
    data = request.json or {}
    for field in ['title','summary','cover','original_url','source','keyword','deep_summary']:
        if field in data:
            setattr(it, field, data.get(field))
    if 'deep_collected' in data:
        it.deep_collected = bool(data.get('deep_collected'))
    db.session.commit()
    return jsonify({'ok': True})

@bp.route('/warehouse/delete/<int:item_id>', methods=['POST'])
@login_required
@admin_required
def warehouse_delete(item_id):
    it = CollectedItem.query.get_or_404(item_id)
    db.session.delete(it)
    db.session.commit()
    return jsonify({'ok': True})

@bp.route('/warehouse/deep_collect', methods=['POST'])
@login_required
@admin_required
def warehouse_deep_collect():
    payload = request.json or {}
    ids = payload.get('ids') or []
    if isinstance(ids, int):
        ids = [ids]
    ids = [int(i) for i in ids if str(i).isdigit()]
    if not ids:
        return jsonify({'error': 'empty_ids'}), 400
    items = CollectedItem.query.filter(CollectedItem.id.in_(ids)).all()
    updated = []
    success_count = 0
    failures = []
    for it in items:
        rule = _find_rule_for_item(it)
        headers = None
        if rule and rule.request_headers:
            try:
                headers = json.loads(rule.request_headers)
            except Exception:
                headers = None
        if not headers:
            headers = {
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
                "Accept-Language": "zh-CN,zh;q=0.9",
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Upgrade-Insecure-Requests": "1",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/116.0.5845.97 Safari/537.36"
            }
        deep_title = ''
        deep_text = ''
        used_fallback = False
        try:
            url = (it.original_url or '').strip()
            if not url:
                continue
            r = requests.get(url, headers=headers, timeout=12, allow_redirects=True, verify=False)
            raw = r.content or b''
            enc = (r.encoding or '').lower()
            if not enc or enc in ('iso-8859-1', 'ascii'):
                enc = (r.apparent_encoding or 'utf-8')
            try:
                html = raw.decode(enc, errors='ignore')
            except Exception:
                html = raw.decode('utf-8', errors='ignore')
            soup = BeautifulSoup(html, 'html.parser')
            for tag in soup(['script','style','noscript']):
                tag.decompose()
            title_node = None
            if rule and (rule.title_xpath or '').strip():
                css = _xpath_to_css(rule.title_xpath)
                if css:
                    title_node = soup.select_one(css)
            if not title_node:
                title_node = soup.select_one('h1') or soup.select_one('title')
            if title_node:
                deep_title = title_node.get_text(strip=True)
            content_node = None
            if rule and (rule.content_xpath or '').strip():
                cssc = _xpath_to_css(rule.content_xpath)
                if cssc:
                    content_node = soup.select_one(cssc)
            if not content_node or not (content_node.get_text(strip=True) if content_node else '').strip():
                used_fallback = True
                candidates = []
                u = (it.original_url or '').lower()
                if 'baijiahao.baidu.com' in u:
                    candidates = ['#article-content','.article-content','.content','.rich-media-content','#content']
                elif ('people.com.cn' in u) or ('people.cn' in u):
                    candidates = ['#rwb_zw','.text_con','.fl.text_conBox','#content','.article']
                elif 'nbd.com.cn' in u:
                    candidates = ['.article-main','.content','#content']
                elif 'news.cn' in u:
                    candidates = ['#p-detail','.detail','#article','.article','#content','.content']
                candidates = candidates + ['article','.content','.article-content','.article','#content','.news-content','.article-body','#article','#js_content','.rich_media_content','.detail-content','.post-content']
                for sel in candidates:
                    n = soup.select_one(sel)
                    if n and n.get_text(strip=True):
                        content_node = n
                        break
            txt = ''
            if content_node:
                txt = content_node.get_text('\n', strip=True)
            else:
                ps = soup.select('p')
                txt = '\n'.join([p.get_text(strip=True) for p in ps])
            if len((txt or '').strip()) < 50:
                meta = soup.select_one('meta[name="description"], meta[property="og:description"]')
                if meta and meta.get('content'):
                    txt = (meta.get('content') or '').strip()
            txt = re.sub(r'[\r\t]+', ' ', txt)
            txt = re.sub(r'\n{3,}', '\n\n', txt)
            deep_text = (txt or '').strip()
            if len(deep_text) > 8000:
                deep_text = deep_text[:8000]
            if deep_text:
                rec = WarehouseDetail.query.filter_by(item_id=it.id).first()
                if not rec:
                    rec = WarehouseDetail(item_id=it.id)
                    db.session.add(rec)
                rec.title = deep_title or (it.title or '')
                rec.content = deep_text
                it.deep_collected = True
            else:
                it.deep_collected = False
            it.deep_summary = deep_text or it.deep_summary or ''
            if deep_title and not (it.title or '').strip():
                it.title = deep_title
            if rule and used_fallback and content_node:
                new_xpath = ''
                node_id = content_node.get('id') if hasattr(content_node, 'get') else None
                node_cls = content_node.get('class')[0] if hasattr(content_node, 'get') and content_node.get('class') else None
                node_tag = getattr(content_node, 'name', None)
                if node_id:
                    new_xpath = f"//*[@id='{node_id}']"
                elif node_tag and node_cls:
                    new_xpath = f"//{node_tag}[@class='{node_cls}']"
                elif node_tag:
                    new_xpath = f"//{node_tag}"
                if new_xpath and new_xpath.strip() and new_xpath.strip() != (rule.content_xpath or '').strip():
                    rule.content_xpath = new_xpath.strip()
                    updated.append({'rule_id': rule.id, 'content_xpath': rule.content_xpath})
            if deep_text:
                success_count += 1
            else:
                failures.append(it.id)
        except Exception:
            pass
    db.session.commit()
    return jsonify({'ok': True, 'updated_rules': updated, 'success': success_count, 'fail': len(failures), 'failed_ids': failures})

@bp.route('/warehouse/ai/analyze', methods=['POST'])
@login_required
@admin_required
def warehouse_ai_analyze():
    # 预留接口：当前返回占位内容
    payload = request.json or {}
    return jsonify({'ok': True, 'message': 'AI 分析功能即将上线', 'echo': payload})

@bp.route('/collect/deep', methods=['POST'])
@login_required
@admin_required
def collect_deep():
    job_id = request.json.get('job_id')
    index = request.json.get('index')
    data = JOBS.get(job_id)
    if not data:
        return jsonify({"error": "not_found"}), 404
    items = data.get('items', [])
    if index is None or index < 0 or index >= len(items):
        return jsonify({"error": "bad_index"}), 400
    item = items[index]
    deep_summary = ""
    try:
        url = item.get('original_url', '')
        headers = BaiduCrawler().headers
        r = requests.get(url, headers=headers, timeout=12, allow_redirects=True)
        raw = r.content or b''
        enc = (r.encoding or '').lower()
        if not enc or enc in ('iso-8859-1', 'ascii'):
            enc = (r.apparent_encoding or 'utf-8')
        try:
            html = raw.decode(enc, errors='ignore')
        except Exception:
            html = raw.decode('utf-8', errors='ignore')

        soup = BeautifulSoup(html, 'html.parser')

        # Remove non-content nodes
        for tag in soup(['script', 'style', 'noscript']):
            tag.decompose()

        # Domain-specific selectors first
        domain_selectors = []
        if 'baijiahao.baidu.com' in url:
            domain_selectors = ['#article-content', '.article-content', '.content', '.rich-media-content', '#content']
        elif 'people.com.cn' in url or 'people.cn' in url:
            domain_selectors = ['#rwb_zw', '.text_con', '.fl.text_conBox', '#content', '.article']
        elif 'nbd.com.cn' in url:
            domain_selectors = ['.article-main', '.content', '#content']
        elif 'news.cn' in url:
            domain_selectors = ['#p-detail', '.detail', '#article', '.article', '#content', '.content']

        candidates = domain_selectors + [
            'article', '.content', '.article-content', '.article', '#content',
            '.news-content', '.article-body', '#article', '#js_content',
            '.rich_media_content', '.detail-content', '.post-content'
        ]

        node = None
        for sel in candidates:
            n = soup.select_one(sel)
            if n and n.get_text(strip=True):
                node = n
                break

        # Fallback strategies
        if not node:
            # Try main element
            node = soup.select_one('main')
        text = ''
        if node:
            text = node.get_text('\n', strip=True)
        else:
            ps = soup.select('p')
            text = '\n'.join([p.get_text(strip=True) for p in ps])

        # Meta description fallback if very short
        if len(text) < 50:
            meta = soup.select_one('meta[name="description"], meta[property="og:description"]')
            if meta and meta.get('content'):
                text = meta.get('content').strip()

        # Normalize whitespace and limit
        text = re.sub(r'[\r\t]+', ' ', text)
        text = re.sub(r'\n{3,}', '\n\n', text)
        deep_summary = (text or '').strip()
        if len(deep_summary) > 8000:
            deep_summary = deep_summary[:8000]
    except Exception:
        deep_summary = ""
    if not deep_summary:
        deep_summary = "未获取到正文，可能内容为动态页面或受保护。"
    item['deep_collected'] = True
    item['deep_summary'] = deep_summary
    return jsonify({"ok": True, "deep_summary": deep_summary})

@bp.route('/collect/store', methods=['POST'])
@login_required
@admin_required
def collect_store():
    job_id = request.json.get('job_id')
    indices = request.json.get('indices', [])
    data = JOBS.get(job_id)
    if not data:
        return jsonify({"error": "not_found"}), 404
    items = data.get('items', [])
    saved = 0
    for i in indices:
        if i < 0 or i >= len(items):
            continue
        it = items[i]
        # default cover if missing
        default_cover = url_for('static', filename='default/hot-news.svg')
        xin_default = url_for('static', filename='default/xinhua-hot-news.svg')
        common_default = url_for('static', filename='default/hot-news.svg')
        default_cover = xin_default if ('news.cn' in (it.get('original_url') or '') or '新华网' in (it.get('source') or '')) else common_default
        obj = CollectedItem(
            title=it.get('title'),
            summary=it.get('summary'),
            cover=(it.get('cover') or '').strip() or default_cover,
            original_url=it.get('original_url'),
            source=it.get('source'),
            keyword=data.get('keyword'),
            deep_collected=bool(it.get('deep_collected')),
            deep_summary=it.get('deep_summary') or "",
            stored=True
        )
        db.session.add(obj)
        saved += 1
    db.session.commit()
    return jsonify({"ok": True, "saved": saved})
