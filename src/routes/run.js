const express = require('express');
const router = express.Router();
const db = require('../db/connection');

// 占位接口：查询节点运行记录列表
router.get('/', (req, res)=>{
  const list = db.prepare('SELECT * FROM node_run').all();
  res.json({code:0, data:list})
})

module.exports = router;
