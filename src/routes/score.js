const express = require('express');
const router = express.Router();
const db = require('../db/connection');

// 占位接口：查询评分记录列表
router.get('/', (req, res)=>{
  const list = db.prepare('SELECT * FROM score_record').all();
  res.json({code:0, data:list})
})

module.exports = router;
