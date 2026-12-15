const express = require('express');
const router = express.Router();
const db = require('../db/connection');

// 占位接口：查询需求列表
router.get('/', (req, res)=>{
  const list = db.prepare('SELECT * FROM requirement').all();
  res.json({code:0, data:list})
})

module.exports = router;
