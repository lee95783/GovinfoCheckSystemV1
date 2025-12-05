from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
from . import db

class Role(db.Model):
    __tablename__ = 'roles'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), unique=True)
    description = db.Column(db.String(255))
    
    # 预定义角色: 'admin', 'user'
    
    def __repr__(self):
        return f'<Role {self.name}>'

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    password_hash = db.Column(db.String(128))
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    role = db.relationship('Role', backref='users')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
        
    @property
    def is_admin(self):
        return self.role and self.role.name == 'admin'

class SystemSetting(db.Model):
    __tablename__ = 'system_settings'
    key = db.Column(db.String(64), primary_key=True)
    value = db.Column(db.Text)

class CollectedItem(db.Model):
    __tablename__ = 'collected_items'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(512))
    summary = db.Column(db.Text)
    cover = db.Column(db.Text)
    original_url = db.Column(db.Text)
    source = db.Column(db.String(256))
    keyword = db.Column(db.String(128))
    deep_collected = db.Column(db.Boolean, default=False)
    deep_summary = db.Column(db.Text)
    stored = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class WarehouseDetail(db.Model):
    __tablename__ = 'warehouse_details'
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('collected_items.id'), unique=True, nullable=False)
    title = db.Column(db.String(512))
    content = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class CollectRule(db.Model):
    __tablename__ = 'collect_rules'
    id = db.Column(db.Integer, primary_key=True)
    site_name = db.Column(db.String(256))
    site = db.Column(db.String(256), nullable=False)
    title_xpath = db.Column(db.String(512))
    content_xpath = db.Column(db.String(512))
    request_headers = db.Column(db.Text)
    enabled = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class AiEngine(db.Model):
    __tablename__ = 'ai_engines'
    id = db.Column(db.Integer, primary_key=True)
    provider = db.Column(db.String(128), nullable=False)
    api_url = db.Column(db.String(512), nullable=False)
    api_key = db.Column(db.Text)
    model_name = db.Column(db.String(256))
    enabled = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
