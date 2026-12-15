import jwt
import psycopg
from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from psycopg.rows import dict_row

app = FastAPI()
issuer = 'http://localhost:8180/auth/realms/university'
keys = jwt.PyJWKClient(issuer.replace('localhost:8180', 'web') +
                       '/protocol/openid-connect/certs', timeout=5)
bearer = HTTPBearer(auto_error=False)


def user(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    if not credentials:
        raise HTTPException(401)
    token = credentials.credentials
    try:
        key = keys.get_signing_key_from_jwt(token)
        claims = jwt.decode(token, key.key, algorithms=['RS256'], issuer=issuer,
                            audience='portal-api', options={'require':['exp','sub','iat']})
    except jwt.PyJWTError:
        raise HTTPException(401)
    if claims.get('azp') != 'portal':
        raise HTTPException(403)
    roles = set(claims.get('realm_access', {}).get('roles', []))
    if not roles.intersection({'student', 'teacher', 'admin'}):
        raise HTTPException(403)
    return roles


def connect():
    db = psycopg.connect('postgresql://portal:local-portal@db/portal', row_factory=dict_row)
    db.execute('CREATE TABLE IF NOT EXISTS news(id serial PRIMARY KEY, message text NOT NULL)')
    return db


class News(BaseModel):
    message: str = Field(min_length=1, max_length=800, pattern=r'\S')


@app.get('/api/news')
def read(roles=Depends(user)):
    with connect() as db:
        return db.execute('SELECT * FROM news ORDER BY id DESC').fetchall()


@app.post('/api/news', status_code=201)
def post(data: News, roles=Depends(user)):
    if not roles.intersection({'teacher','admin'}):
        raise HTTPException(403)
    with connect() as db:
        return db.execute('INSERT INTO news(message) VALUES (%s) RETURNING *',
                          (data.message,)).fetchone()


@app.delete('/api/news/{number}')
def delete(number: int, roles=Depends(user)):
    if 'admin' not in roles:
        raise HTTPException(403)
    with connect() as db:
        if not db.execute('DELETE FROM news WHERE id=%s', (number,)).rowcount:
            raise HTTPException(404)
        return {'deleted': number}
