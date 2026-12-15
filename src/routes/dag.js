const express = require('express');
const router = express.Router();
const db = require('../db/connection');

// 占位接口：查询DAG任务图列表
router.get('/', (req, res)=>{
  const list = db.prepare('SELECT * FROM dag_graph').all();
  res.json({code:0, data:list})
})

module.exports = router;
