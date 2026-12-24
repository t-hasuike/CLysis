"""AWS 共通: セッション、要求回数の予算、明示的な再試行、アカウント確認。読み取り API だけを呼ぶ。"""
import time

THROTTLE = {"ThrottlingException", "Throttling", "TooManyRequestsException", "RequestLimitExceeded",
            "ServiceUnavailableException", "ServiceUnavailable", "InternalFailure", "InternalServerError"}
DENIED = {"AccessDeniedException", "AccessDenied", "UnauthorizedOperation", "UnrecognizedClientException",
          "InvalidClientTokenId", "ExpiredTokenException", "ExpiredToken"}


class BudgetExceeded(Exception):
    pass


class AwsError(Exception):
    def __init__(self, reason, code):
        super().__init__("%s (%s)" % (reason, code))
        self.reason, self.code = reason, code


def error_code(e):
    resp = getattr(e, "response", None)
    if isinstance(resp, dict):
        return (resp.get("Error") or {}).get("Code")
    return None


class Budget:
    def __init__(self, max_requests, sleep=time.sleep):
        self.max, self.used, self.sleep = max_requests, 0, sleep

    def call(self, fn, **kwargs):
        """1 回の API 呼び出し。スロットリングと一時障害だけ、残予算内で最大 2 回やり直す。"""
        attempt = 0
        while True:
            if self.used >= self.max:
                raise BudgetExceeded()
            self.used += 1
            try:
                return fn(**kwargs)
            except Exception as e:  # botocore の例外型に依存しない
                code = error_code(e)
                if code in THROTTLE and attempt < 2:
                    attempt += 1
                    self.sleep(attempt * 2)
                    continue
                if code in DENIED:
                    raise AwsError("permission_denied", code)
                raise AwsError("fetch_failed", code or type(e).__name__)


def default_session(profile, region):
    import boto3
    return boto3.Session(profile_name=profile, region_name=region)


def versions():
    try:
        import boto3
        import botocore
        return {"boto3": boto3.__version__, "botocore": botocore.__version__}
    except ImportError:
        return None


def clients(session, names):
    """自動再試行を止め、設定ファイル由来のカスタムエンドポイントを無視するクライアントを作る。"""
    try:
        from botocore.config import Config
        cfg = Config(retries={"total_max_attempts": 1}, ignore_configured_endpoint_urls=True)
    except ImportError:
        cfg = None
    return [session.client(n, config=cfg) for n in names]


def open_source(run, src, service, session_factory, sleep):
    """依存・認証・アカウントを確認し (budget, client, gap関数, gaps) を返す。使えなければ client は None。"""
    sid, gaps = src["id"], []
    st = run.src(sid)
    st["limits"] = dict(src["limits"])

    def gap(scope, reason, impact, nxt):
        gaps.append(run.add_gap(sid, scope, reason, impact, nxt))

    budget = Budget(src["limits"]["max_requests"], sleep)
    if session_factory is None:
        v = versions()
        if v is None:
            gap("ソース全体", "dependency_missing", "このソースの動的証拠は無い",
                "Python 3 と boto3 を用意して新規ランで再実行する（実行中にはインストールしない）")
            return budget, None, gap, gaps, "skipped"
        run.state["tools"].update(v)
        session_factory = default_session
    try:
        session = session_factory(src["profile"], src["region"])
        sts, client = clients(session, ["sts", service])
        account = budget.call(sts.get_caller_identity).get("Account")
    except (AwsError, BudgetExceeded) as e:
        reason = e.reason if isinstance(e, AwsError) else "limit_reached"
        gap("認証の確認（STS）", reason, "このソースの動的証拠は無い", "プロファイルと権限を確認する")
        return budget, None, gap, gaps, "failed"
    except Exception as e:
        gap("プロファイル %s の読み込み（%s）" % (src["profile"], type(e).__name__), "fetch_failed",
            "このソースの動的証拠は無い", "プロファイル名と認証の有効期限を確認する")
        return budget, None, gap, gaps, "failed"
    run.log_op(sid, "sts:GetCallerIdentity", {}, 1, 1)
    if account != src["account_id"]:
        gap("認証先アカウントが設定と一致しない", "config_invalid",
            "誤ったアカウントを読まないよう取得を中止した", "profile と account_id の組を確認する")
        return budget, None, gap, gaps, "failed"
    return budget, client, gap, gaps, None


def base_locator(src, typ):
    return {"type": typ, "account_id": src["account_id"], "region": src["region"]}
