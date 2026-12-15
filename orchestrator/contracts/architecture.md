# P1 架构 Agent 与 Design Spec 交接契约

## 输入

P2 提供已确认且有版本号的 `ConfirmedPrd`。其中每个 `RequirementRef` 必须带有
稳定的 `requirement_id` 和至少一个 `acceptance_id`。

## P1 输出

`DesignSpec` 必须包含：

- 模块、模块职责、文件范围和模块依赖；
- 接口、所属模块、接口契约和依赖；
- 每个需求/验收编号到模块、接口和证据位置的映射；
- `design_id`、`version`、`revision_no` 和评审状态。

## 生命周期

```text
DRAFT
  -> REVIEW
     -> REVIEW_APPROVED -> CONFIRMED -> HANDOFF -> ACKNOWLEDGED
     -> CHANGES_REQUESTED -> REVISE -> DRAFT（revision_no + 1）
```

任何修订都必须重新通过编号完整性校验。`CONFIRMED` 版本不可原地修改。

## P2 PM 签收

`ArchitectureDesignService.acknowledge()` 返回带以下字段的 `DesignHandoff`：

```text
handoff_id
design_id
design_version
prd_id
prd_version
requirement_ids
acceptance_mappings
sent_at
acknowledged_by
acknowledged_at
```

P2 生成 WBS 时必须以 `design_version` 和 `acceptance_mappings` 为输入，并把这些
编号写入任务的需求来源字段。不得重新生成或删除原始编号。

## 模型扩展

默认 `ArchitectureAgent` 不依赖大模型，便于离线测试。真实模型实现通过
`design_hook(prd, change_notes) -> (modules, interfaces, mappings)` 注入；
无论生成器来自规则还是模型，都必须经过 `ArchitectureDesignService` 的统一校验、
评审、确认和签收。
