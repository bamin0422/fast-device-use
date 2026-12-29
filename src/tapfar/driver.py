"""플랫폼별 눈·손을 고른다. 쓰는 쪽은 항상 `from tapfar import driver` 다."""
import sys

if sys.platform == "darwin":
    from tapfar import driver_mac as _impl
else:
    from tapfar import driver_pc as _impl

sys.modules[__name__] = _impl  # mock.patch 와 내부 참조가 같은 모듈 하나를 보게 한다
