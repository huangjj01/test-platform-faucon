"""平台业务表。分三块：

- 组织与鉴权：Team、UserProfile、ApiToken
- 接口自动化：AutoApiInfo（用例头）→ AutoApiStep（步骤）→ AutoApiAssertion（断言），
  以及执行记录 AutoApiRun、开发提的执行申请 AutoApiExecuteRequest
- 辅助能力：MockApiInfo；压测用例 BenchmarkTesting、业务线及其配置文件、
  以及一次扩容/作业产生的容器记录 BenchmarkWorker

用例名只在团队内唯一（team + name）。接口的请求参数和断言同时存在两处：
用例头上的 headers/query/body/assertion 是历史单接口字段，真正执行时以
AutoApiStep / AutoApiAssertion 为准；保存时会把第一步同步回用例头，方便列表展示。
"""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Team(models.Model):
    """团队。用例、执行记录、执行申请都挂在团队下，非管理员只能看到本团队数据。"""
    id = models.BigAutoField(primary_key=True)
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=100)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_teams',
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'team'
        ordering = ['id']

    def __str__(self):
        return self.name


class UserProfile(models.Model):
    """Django User 的一对一扩展：所属团队和业务角色。

    平台管理员不看这个表，直接用 User.is_superuser 判断。
    is_team_owner 只对 tester 有意义：测试 Owner 才能审批本团队的执行申请。
    """

    ROLE_DEVELOPER = 'developer'
    ROLE_TESTER = 'tester'
    ROLE_CHOICES = [
        (ROLE_DEVELOPER, 'developer'),
        (ROLE_TESTER, 'tester'),
    ]

    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    team = models.ForeignKey(
        Team,
        on_delete=models.PROTECT,
        related_name='members',
    )
    role = models.CharField(max_length=16, choices=ROLE_CHOICES)
    is_team_owner = models.BooleanField(default=False)
    updated_time = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'user_profile'

    def __str__(self):
        return f'{self.user_id}:{self.role}'


class AutoApiInfo(models.Model):
    """接口自动化用例头。

    host/uri/method/headers/query/body 是第一步的镜像，多步骤用例以 steps 为准。
    assertion（期望状态码）和 assertion_data（``path:expect`` 文本）是旧版单断言，
    新数据写在 AutoApiAssertion；assertions 文本字段同样是遗留，读取时优先用关联行。
    stop_on_fail 为真时，一步断言失败就跳过后续断言（多步骤时由 runner 按步骤报告）。
    status / last_response 是最近一次执行的结果，last_response 存 JSON 报告。
    """

    id = models.BigAutoField(primary_key=True)
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name='cases',
    )
    name = models.CharField(max_length=100)
    group = models.CharField(max_length=100, db_index=True)
    host = models.CharField(max_length=256)
    uri = models.CharField(max_length=256)
    method = models.CharField(max_length=16, default='GET')
    headers = models.TextField(blank=True, default='')
    query = models.TextField(blank=True, default='')
    body = models.TextField(blank=True, default='')
    assertion = models.IntegerField(default=200)
    assertion_data = models.CharField(max_length=500, blank=True, null=True)
    assertions = models.TextField(blank=True, default='')
    stop_on_fail = models.BooleanField(default=False)
    status = models.CharField(max_length=16, default='init')
    last_response = models.TextField(blank=True, default='')
    create_time = models.DateTimeField(default=timezone.now)
    updated_time = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_api_info'
        ordering = ['-create_time']
        unique_together = [('team', 'name')]


class AutoApiStep(models.Model):
    """用例中的一个 HTTP 步骤，按 seq 从小到大执行。

    headers/query/body/extracts 都以 JSON 文本存储。extracts 形如
    ``[{"as": "token", "path": "data.token"}]``，执行后写入变量表，
    后续步骤可以用 ``${token}`` 引用。没有步骤行的老用例，运行时会合成一个虚拟步骤。
    """

    id = models.BigAutoField(primary_key=True)
    case = models.ForeignKey(
        AutoApiInfo,
        on_delete=models.CASCADE,
        related_name='steps',
    )
    seq = models.PositiveIntegerField()
    name = models.CharField(max_length=100, blank=True, default='')
    host = models.CharField(max_length=256)
    uri = models.CharField(max_length=256)
    method = models.CharField(max_length=16, default='GET')
    headers = models.TextField(blank=True, default='')
    query = models.TextField(blank=True, default='')
    body = models.TextField(blank=True, default='')
    extracts = models.TextField(blank=True, default='[]')
    updated_time = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_api_step'
        ordering = ['seq', 'id']
        unique_together = [('case', 'seq')]


class AutoApiAssertion(models.Model):
    """挂在某个步骤上的一条断言。type 为 status / json / db，具体参数在 spec（JSON）。

    last_passed / last_actual / last_message 是最近一次执行回写的结果，
    列表接口会带出来，前端不用再解析整份运行报告。
    """

    id = models.BigAutoField(primary_key=True)
    case = models.ForeignKey(
        AutoApiInfo,
        on_delete=models.CASCADE,
        related_name='assertion_rows',
    )
    step = models.ForeignKey(
        AutoApiStep,
        on_delete=models.CASCADE,
        related_name='assertion_rows',
    )
    seq = models.PositiveIntegerField()
    type = models.CharField(max_length=16)
    spec = models.TextField(blank=True, default='{}')
    last_passed = models.BooleanField(null=True, blank=True)
    last_actual = models.TextField(blank=True, default='')
    last_message = models.CharField(max_length=500, blank=True, default='')
    updated_time = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_api_assertion'
        ordering = ['seq', 'id']
        unique_together = [('step', 'seq')]


class AutoApiRun(models.Model):
    """一次执行。单用例时 case_name 有值、group 为空；整组执行相反。

    status 是调度状态（running / finished / failed），不是断言是否通过；
    断言结论在 summary JSON 里。trigger：manual、schedule、single、approved。
    """

    id = models.BigAutoField(primary_key=True)
    team = models.ForeignKey(
        Team,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='runs',
    )
    case_name = models.CharField(max_length=100, blank=True, default='')
    group = models.CharField(max_length=100, db_index=True)
    trigger = models.CharField(max_length=16, default='manual')
    status = models.CharField(max_length=16, default='running')
    summary = models.TextField(blank=True, default='')
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_by = models.CharField(max_length=64, blank=True, default='')

    class Meta:
        db_table = 'auto_api_run'
        ordering = ['-started_at']


class ReviewCase(models.Model):
    """给人评审的测试用例。由需求和内置 skill 生成，通过后才能生成自动化草稿。

    steps 是 JSON 数组，元素为 ``{"action": "...", "expected": "..."}``。
    内容一旦修改，status 回到 draft，需要重新通过。
    """

    STATUS_DRAFT = 'draft'
    STATUS_ACCEPTED = 'accepted'
    STATUS_REJECTED = 'rejected'

    id = models.BigAutoField(primary_key=True)
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name='review_cases',
    )
    title = models.CharField(max_length=200)
    precondition = models.TextField(blank=True, default='')
    priority = models.CharField(max_length=8, default='P1')
    skill = models.CharField(max_length=32)
    steps = models.TextField(blank=True, default='[]')
    requirement = models.TextField(blank=True, default='')
    status = models.CharField(max_length=16, default=STATUS_DRAFT, db_index=True)
    created_by = models.CharField(max_length=64, blank=True, default='')
    create_time = models.DateTimeField(default=timezone.now)
    updated_time = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'review_case'
        ordering = ['-id']


class ApiToken(models.Model):
    """Agent / CI 用的访问令牌。只存 SHA-256 和前 12 位前缀，明文创建时返回一次。

    scopes 是 JSON 数组，例如 ``["case:read", "case:execute"]``，``case:*`` 表示该前缀下全部。
    """

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='api_tokens',
    )
    name = models.CharField(max_length=64)
    token_prefix = models.CharField(max_length=16, db_index=True)
    token_hash = models.CharField(max_length=64, unique=True)
    scopes = models.TextField(blank=True, default='[]')
    is_active = models.BooleanField(default=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'api_token'
        ordering = ['-created_at']

    def scope_list(self):
        """解析 scopes 文本。损坏或非数组时返回空列表，等价于该 token 没有任何 scope。"""
        import json
        try:
            parsed = json.loads(self.scopes or '[]')
        except (TypeError, ValueError):
            return []
        if isinstance(parsed, list):
            return [str(item) for item in parsed]
        return []


class AutoApiExecuteRequest(models.Model):
    """开发提交、测试 Owner 审批的执行申请。

    同一团队内，同一个用例或同一个分组同时只能有一条 pending。
    审批通过后异步执行，产生的 AutoApiRun 回写到 run。
    stop_on_fail 为 NULL 时，执行器回落到用例自身的配置。
    """

    TYPE_SINGLE = 'single'
    TYPE_GROUP = 'group'
    TYPE_CHOICES = [
        (TYPE_SINGLE, 'single'),
        (TYPE_GROUP, 'group'),
    ]
    STATUS_PENDING = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'pending'),
        (STATUS_APPROVED, 'approved'),
        (STATUS_REJECTED, 'rejected'),
        (STATUS_CANCELLED, 'cancelled'),
    ]

    id = models.BigAutoField(primary_key=True)
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name='execute_requests',
    )
    request_type = models.CharField(max_length=16, choices=TYPE_CHOICES)
    case_name = models.CharField(max_length=100, blank=True, default='')
    group = models.CharField(max_length=100, blank=True, default='')
    stop_on_fail = models.BooleanField(null=True, blank=True)
    remark = models.CharField(max_length=500, blank=True, default='')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='auto_api_execute_requests',
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_execute_requests',
    )
    review_message = models.CharField(max_length=500, blank=True, default='')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    run = models.ForeignKey(
        AutoApiRun,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='execute_requests',
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'auto_api_execute_request'
        ordering = ['-created_at']


class MockApiInfo(models.Model):
    """按请求 path 精确匹配的 Mock。delay 单位是毫秒；response 存响应体原文。"""

    id = models.BigAutoField(primary_key=True)
    path = models.CharField(max_length=256, unique=True)
    response = models.TextField()
    status = models.IntegerField(default=200)
    delay = models.IntegerField(blank=True, null=True)
    create_time = models.DateTimeField(default=timezone.now)
    updated_time = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'mock_api_info'
        ordering = ['-create_time']


class BenchmarkTesting(models.Model):
    """一条压测用例。bench_type 为 http / kafka / locust，字段按类型复用，很多是历史命名：

    - http：threads、duration、connections、qps、urls（目标 URL）、http_type（方法）、
      msg（请求体）、headers
    - kafka：topic、key、count（循环次数，0 表示持续）、delay、thread_ops、msg、headers
    - locust：file（上传脚本的相对路径）、biz_name

    instance 是 Kafka/Locust 选中的 Agent 主机。run_id 指向本次 HTTP 作业或扩容批次。
    status：init / running / finished / failed / stopped。result 存 JSON 文本。
    """

    id = models.CharField(default=uuid.uuid4, primary_key=True, max_length=64)
    name = models.CharField(max_length=64, unique=True)
    biz_name = models.CharField(max_length=64, blank=True, default='')
    bench_type = models.CharField(max_length=64)
    status = models.CharField(max_length=32, default='init', blank=True)
    result = models.TextField(blank=True, null=True)
    msg = models.TextField(blank=True, null=True)
    headers = models.CharField(max_length=512, blank=True, null=True)
    count = models.CharField(max_length=64, blank=True, default='')
    delay = models.CharField(max_length=64, blank=True, default='')
    thread_ops = models.CharField(max_length=64, blank=True, default='')
    topic = models.CharField(max_length=64, blank=True, null=True)
    key = models.CharField(max_length=256, blank=True, null=True)
    http_type = models.CharField(max_length=64, blank=True, null=True)
    file = models.CharField(max_length=256, blank=True, null=True)
    instance = models.CharField(max_length=64, blank=True, null=True)
    threads = models.CharField(max_length=32, blank=True, null=True)
    duration = models.CharField(max_length=32, blank=True, null=True)
    connections = models.CharField(max_length=32, blank=True, null=True)
    qps = models.CharField(max_length=32, blank=True, null=True)
    urls = models.CharField(max_length=1024, blank=True, null=True)
    run_id = models.CharField(max_length=64, blank=True, default='')
    create_time = models.DateTimeField(default=timezone.now)
    updated_time = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'benchmark_testing'
        ordering = ['-create_time']


class BenchmarkBusiness(models.Model):
    """压测业务线，只是一个名字，用来给用例和上传文件分组。"""

    id = models.AutoField(primary_key=True)
    biz_name = models.CharField(max_length=64, unique=True)
    create_time = models.DateTimeField(default=timezone.now)
    updated_time = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'benchmark_business'


class BenchmarkBusinessCfg(models.Model):
    """业务线下的一份已上传文件（Locust 脚本等）。file 是 MEDIA_ROOT 下的相对路径。"""

    id = models.AutoField(primary_key=True)
    biz_name = models.CharField(max_length=64, db_index=True)
    path = models.CharField(max_length=256, blank=True, default='')
    file = models.CharField(max_length=256, blank=True, null=True)
    create_time = models.DateTimeField(default=timezone.now)
    updated_time = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'benchmark_business_cfg'
        ordering = ['-create_time']


class BenchmarkWorker(models.Model):
    """一次扩容或 HTTP 作业拉起的容器。

    host + port 是平台回调 Agent 的地址；HTTP 作业容器不对外提供端口，port 记 0、
    host 记 local-docker。cleanup 时按 run_id 停掉并删除 status=running 的记录。
    """

    id = models.BigAutoField(primary_key=True)
    run_id = models.CharField(max_length=64, db_index=True)
    bench_type = models.CharField(max_length=32)
    container_id = models.CharField(max_length=128)
    container_name = models.CharField(max_length=128)
    host = models.CharField(max_length=128)
    port = models.IntegerField()
    status = models.CharField(max_length=16, default='running')
    create_time = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'benchmark_worker'
        ordering = ['-create_time']


class UiProject(models.Model):
    """团队下的一个前端。用例只引用项目，地址、视口和登录态不写进每条用例。

    storage_state 是 var/ui 下的相对路径，空表示不注入登录态。
    密钥在 UiSecret，列表接口不返回值。
    """

    id = models.BigAutoField(primary_key=True)
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name='ui_projects',
    )
    name = models.CharField(max_length=64)
    base_url = models.CharField(max_length=256)
    browser = models.CharField(max_length=16, default='chromium')
    viewport_width = models.PositiveIntegerField(default=1440)
    viewport_height = models.PositiveIntegerField(default=900)
    storage_state = models.CharField(max_length=256, blank=True, default='')
    login_path = models.CharField(max_length=128, blank=True, default='')
    headless = models.BooleanField(default=True)
    action_timeout_ms = models.PositiveIntegerField(default=30000)
    case_timeout_s = models.PositiveIntegerField(default=180)

    class Meta:
        db_table = 'ui_project'
        ordering = ['id']
        unique_together = [('team', 'name')]


class UiSecret(models.Model):
    """项目密钥。value 明文落库，任何 GET 都不返回它。"""

    id = models.BigAutoField(primary_key=True)
    project = models.ForeignKey(
        UiProject,
        on_delete=models.CASCADE,
        related_name='secrets',
    )
    name = models.CharField(max_length=64)
    value = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'ui_secret'
        unique_together = [('project', 'name')]


class UiCase(models.Model):
    """UI 用例头。name 在团队内唯一。browser 空串表示跟项目。

    status 是最近一次结论：init / running / passed / failed / env_failed / stopped。
    一步失败后是否停掉后续步骤由 stop_on_fail 决定，默认停。
    """

    id = models.BigAutoField(primary_key=True)
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name='ui_cases',
    )
    project = models.ForeignKey(
        UiProject,
        on_delete=models.PROTECT,
        related_name='cases',
    )
    name = models.CharField(max_length=100)
    group = models.CharField(max_length=100, blank=True, default='', db_index=True)
    browser = models.CharField(max_length=16, blank=True, default='')
    stop_on_fail = models.BooleanField(default=True)
    status = models.CharField(max_length=16, default='init')
    last_run = models.ForeignKey(
        'UiRun',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
    )

    class Meta:
        db_table = 'ui_case'
        ordering = ['-id']
        unique_together = [('team', 'name')]


class UiStep(models.Model):
    """有序动作。spec 是 JSON 文本，形状由 action 决定。保存时整单替换。"""

    id = models.BigAutoField(primary_key=True)
    case = models.ForeignKey(
        UiCase,
        on_delete=models.CASCADE,
        related_name='steps',
    )
    seq = models.PositiveIntegerField()
    name = models.CharField(max_length=100, blank=True, default='')
    action = models.CharField(max_length=32)
    spec = models.TextField(blank=True, default='{}')

    class Meta:
        db_table = 'ui_step'
        ordering = ['seq', 'id']
        unique_together = [('case', 'seq')]


class UiRun(models.Model):
    """一次 UI 执行。status 是调度状态，conclusion 是断言或环境结论。

    一个 run 一个容器，容器名写在 container_name。产物目录 artifact_dir
    相对 var/ui，不放 MEDIA_ROOT。
    """

    id = models.BigAutoField(primary_key=True)
    team = models.ForeignKey(
        Team,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ui_runs',
    )
    case = models.ForeignKey(
        UiCase,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='runs',
    )
    case_name = models.CharField(max_length=100, blank=True, default='')
    group = models.CharField(max_length=100, blank=True, default='')
    trigger = models.CharField(max_length=16, default='single')
    status = models.CharField(max_length=16, default='running', db_index=True)
    conclusion = models.CharField(max_length=16, blank=True, default='')
    summary = models.TextField(blank=True, default='')
    artifact_dir = models.CharField(max_length=256, blank=True, default='')
    exit_code = models.IntegerField(null=True, blank=True)
    container_id = models.CharField(max_length=128, blank=True, default='')
    container_name = models.CharField(max_length=128, blank=True, default='')
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_by = models.CharField(max_length=64, blank=True, default='')

    class Meta:
        db_table = 'ui_run'
        ordering = ['-started_at']
