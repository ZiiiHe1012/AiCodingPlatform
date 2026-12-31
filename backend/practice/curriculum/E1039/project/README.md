# history-cursor

操作历史按时间和编号升序展示。旧游标只比较时间，同一时刻的记录跨页时会丢失。修复分页边界与下一页游标。

## 任务
1. page(records, cursor, limit) 返回 {items, next_cursor}。记录含整数 created 和唯一字符串 id，按 (created, id) 升序排序。limit 为正整数。
2. cursor 为 null 或 [created, id]，只返回严格大于游标的记录，即使游标对应的记录已删除也可继续。仅当后面仍有记录时 next_cursor 为本页末条的 [created, id]，否则为 null。
3. 不得修改输入，补充同一时间戳跨页、空结果与已删除游标的测试。

## 运行
python -m unittest discover -s tests -v
