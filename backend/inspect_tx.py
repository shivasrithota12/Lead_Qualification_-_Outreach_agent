from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from app.database.base import Base
from app.models.user import User
from app.models.lead import Lead
import uuid

eng = create_engine('sqlite:///:memory:', connect_args={'check_same_thread': False})

@event.listens_for(eng, 'connect')
def set_fk(dbapi_conn, _):
    dbapi_conn.cursor().execute('PRAGMA foreign_keys=ON')

Base.metadata.create_all(bind=eng)
conn = eng.connect()
tx = conn.begin()
sess = Session(bind=conn)
user = User(id=uuid.uuid4(), name='u', email='u@test.com', password_hash='x', is_active=True)
sess.add(user)
sess.flush()
lead = Lead(id=uuid.uuid4(), owner_id=user.id, name='l', email='e', company='c', job_title='j', industry='i', status='new')
sess.add(lead)
sess.flush()
print('before commit row exists? ', sess.query(Lead).filter(Lead.id == lead.id).first())
sess.commit()
print('after commit row exists? ', sess.query(Lead).filter(Lead.id == lead.id).first())
try:
    with sess.begin_nested():
        raise RuntimeError('fail')
except Exception:
    pass
print('after nested rollback row exists? ', sess.query(Lead).filter(Lead.id == lead.id).first())
sess.rollback()
print('after session rollback row exists? ', sess.query(Lead).filter(Lead.id == lead.id).first())
