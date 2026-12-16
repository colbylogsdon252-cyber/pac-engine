// Independent Node HTTP client. No PAC SDK or Python client dependency.
import http from 'node:http';
import fs from 'node:fs';
const port = Number(process.argv[2]);
const key = fs.readFileSync(process.argv[3], 'utf8').trim();
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
function request(c) {
  return new Promise((resolve, reject) => {
    const headers = {'Content-Type': 'application/json'};
    if (c.auth !== 'missing') headers.Authorization = 'Bearer ' + (c.auth === 'wrong' ? 'incorrect' : key);
    if (c.body !== undefined) headers['Content-Length'] = Buffer.byteLength(c.body);
    const unavailable = () => resolve({id:c.id,status:null,body:null,transport:'unavailable'});
    const req = http.request({hostname:'127.0.0.1',port,path:c.path,method:c.method,headers,agent:false}, res => {
      let size = 0; const chunks = [];
      res.on('data', chunk => {
        size += chunk.length;
        if (size > 65536) { reject(new Error('response limit')); req.destroy(); }
        else chunks.push(chunk);
      });
      res.on('error', unavailable);
      res.on('end', () => {
        let body = null;
        try { body = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch {}
        resolve({id:c.id,status:res.statusCode,body,transport:'http'});
      });
    });
    const timer = setTimeout(() => req.destroy(new Error('deadline')), 5000);
    req.on('close', () => clearTimeout(timer));
    req.on('error', unavailable);
    req.end(c.body);
  });
}
const rows = [];
for (const c of cases) rows.push(await request(c));
console.log(JSON.stringify(rows));
