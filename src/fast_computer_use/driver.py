"""플랫폼별 눈·손을 고른다. 쓰는 쪽은 항상 `from fast_computer_use import driver` 다."""
import sys

if sys.platform == "darwin":
    from fast_computer_use import driver_mac as _impl
else:
    from fast_computer_use import driver_pc as _impl

sys.modules[__name__] = _impl  # mock.patch 와 내부 참조가 같은 모듈 하나를 보게 한다
