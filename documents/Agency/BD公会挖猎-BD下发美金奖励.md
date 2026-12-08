# 如何给挖猎公会的 BD 下发美金奖励
> **环境**：Stage 测试（开发者后台 + MOA）。规则对照 [`BD系统.md`](./BD系统.md) 第三节「公会挖猎」、第五节「奖励与到账规则」。  
> **截图**：`platform/web_agent/keynote/bd_guild_bd_usd_reward/assets/`（文中引用 `/keynote/bd_guild_bd_usd_reward/assets/…`）。

---


## 使用说明

第一步：去Yaahlan管理后台-用户运营-挖猎管理-公会列表，点击新增按钮，直接绑定

1、如何挑选公会：挑选过去薪资周期有薪资未被绑定的公会
2、返利日期：填写有薪资周期的初始日期
![image.png](/keynote/bd_guild_bd_usd_reward/assets/image.png)


第二步：可能需要去算薪应得页面点击人工上传对比通过
![image.png](/keynote/bd_guild_bd_usd_reward/assets/image_2d77d1.png)

第三步：执行MOA出历史周期薪资

![image.png](/keynote/bd_guild_bd_usd_reward/assets/image_d0f0c3.png)

第四步：在后台同意打款
![image.png](/keynote/bd_guild_bd_usd_reward/assets/image_354865.png)

第五步：调度中心运行【BD每日出单】（因为每日的审批工单是定时批量出的）
![image.png](/keynote/bd_guild_bd_usd_reward/assets/image_4fa3d7.png)

第六步：通过美金工单后，去BD账号查看是否到账（美金进个人钱包或公会钱包，以BD是否为主播身份判断）
