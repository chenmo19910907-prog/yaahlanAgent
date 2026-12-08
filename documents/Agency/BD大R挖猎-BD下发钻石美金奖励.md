# 如何给挖猎大 R 用户的 BD 下发钻石和美金奖励
> **环境**：Stage 测试（开发者后台 + MOA）。规则对照 [`BD系统.md`](./BD系统.md) 第三节「大R 挖猎」、第五节「奖励与到账规则」。  
> **截图**：`platform/web_agent/keynote/bd_big_r_bd_reward/assets/`（文中引用 `/keynote/bd_big_r_bd_reward/assets/…`）。

---


## 使用说明

第一步：去Yaahlan管理后台-用户运营-挖猎管理-大R列表，点击新增按钮，直接绑定


![image.png](/keynote/bd_big_r_bd_reward/assets/image.png)

第二步：将被绑定大R用户vip等级升到2及级以上

第三步：将大R用户从周期内变为周期外，结算日期填当日 yyyyMMdd

![image.png](/keynote/bd_big_r_bd_reward/assets/image_084f66.png)

第四步：运行调度中心【BD大R结算】任务，将用户后台【累充周期中】状态变为【待审批】
https://cube.wemomo.com/#/application?corp=alpha&env=stage&appkey=momo.bpm.biz.gameplatform.overseas-yaahlan-cms-moa

![image.png](/keynote/bd_big_r_bd_reward/assets/image_e6613f.png)

第五步：后台对应大R列表的操作列，点击同意打款

第六步：调度中心运行【BD每日出单】（因为每日的审批工单是定时批量出的）
![image.png](/keynote/bd_big_r_bd_reward/assets/image_5a35a8.png)

第7步：通过钻石工单和美金工单后，去BD账号查看是否到账（钻石进个人钱包，美金进个人钱包或公会钱包，以BD是否为主播身份判断）
