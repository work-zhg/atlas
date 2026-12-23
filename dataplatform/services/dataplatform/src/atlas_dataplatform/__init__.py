"""数据平台（c4-model/dataplatform/design-dataplatform.html）。

七个领域，依赖只往下走：

    schedule   调度：哪一天的哪些任务现在能跑        execution  执行：把一条任务从头带到尾
    outlet     企业发布库：每个企业一个出口          release    检查与发布：对上账才换上去
    catalog    目录：有哪些表、怎么来、谁是上游      runs       任务运行：排队、租约、重试
    warehouse  分析库访问：给 StarRocks 发语句的唯一入口

两个进程用同一份代码：`serve`（定义、调度、运营接口）和 `worker`（执行器），只通过元数据库配合。
"""
