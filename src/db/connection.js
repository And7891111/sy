const Database = require('better-sqlite3');
const path = require('path');

const db = new Database(path.join(__dirname, '../../data/taskflow.db'));
db.pragma('foreign_keys = ON'); // 开启外键约束

module.exports = db;
