const test = require('node:test');
const assert = require('node:assert/strict');
const request = require('node:http').request;

const app = require('../app');

function httpGet(app, path) {
  return new Promise((resolve, reject) => {
    const server = app.listen(0, () => {
      const port = server.address().port;
      const req = request({ hostname: '127.0.0.1', port, path, method: 'GET' }, (res) => {
        let body = '';
        res.on('data', (chunk) => { body += chunk; });
        res.on('end', () => {
          server.close(() => resolve({ status: res.statusCode, body }));
        });
      });
      req.on('error', (err) => {
        server.close(() => reject(err));
      });
      req.end();
    });
  });
}

test('GET /api/health 返回运行状态', async () => {
  const { status, body } = await httpGet(app, '/api/health');
  assert.equal(status, 200);
  assert.deepEqual(JSON.parse(body), { code: 0, msg: '骨架服务正常运行' });
});

test('GET / 返回前端占位首页', async () => {
  const { status, body } = await httpGet(app, '/');
  assert.equal(status, 200);
  assert.match(body, /Taskflow 骨架服务/);
});
