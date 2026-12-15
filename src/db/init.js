const fs = require('fs');
const path = require('path');
const db = require('./connection');

const sqlText = fs.readFileSync(path.join(__dirname, 'schema.sql'), 'utf-8');
db.exec(sqlText);
console.log('✅ 数据库占位表初始化完成');

module.exports = db;
