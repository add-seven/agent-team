<!-- 子 Agent 回传给 CTO 的统一格式：总长度严格 ≤15 行，不粘贴代码或制品全文，所有细节留在仓库制品与日志中。 -->
status: done                   # done | blocked | needs_clarification
artifacts:
  - <路径>@<短hash>            # 本次产出或更新并已提交的制品
evidence:
  - <命令> => exit=0 (<日志路径>)
findings: blocker=0, major=0, minor=0, question=0   # 无发现项写 none；rework 时写已置为 fixed 的 ID
open_questions:
  - 无                         # 仅在 needs_clarification / blocked 时写具体需裁决的问题（≤2 条）
summary: |
  1. <一句话说明完成了什么与核心结论>
  2. <如有偏离、阻塞原因或下游需注意的要点，写在这里；总计不超过 5 行>
