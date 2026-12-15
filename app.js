const express = require('express');
const cors = require('cors');
const path = require('path');
// 启动时初始化数据库表
require('./src/db/init');

const app = express();
const PORT = 3000;

app.use(cors());
app.use(express.json());

// 健康检查接口，用来验证服务跑起来了
app.get('/api/health', (req, res) => {
  res.json({code:0, msg:'骨架服务正常运行'});
});

// 预留路由挂载，现在注释，后续契约定稿再打开
// app.use('/api/requirement', require('./src/routes/requirement'))
// app.use('/api/dag', require('./src/routes/dag'))
// app.use('/api/run', require('./src/routes/run'))
// app.use('/api/review', require('./src/routes/review'))
// app.use('/api/score', require('./src/routes/score'))

// 前端静态资源托管
app.use(express.static(path.join(__dirname, 'frontend')));

if (require.main === module) {
  app.listen(PORT, ()=>{
    console.log(`🚀 骨架服务启动成功，访问地址：http://localhost:${PORT}`);
  });
}

module.exports = app;
