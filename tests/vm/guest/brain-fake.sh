. /run/test/lib.sh
say "нейросеть ненастоящая, саму модель это не проверяет"
. /run/test/fake.sh
if ! fake_start; then
    say "FAIL  подставная модель не запустилась"
    bad=1
    finish
    exit 1
fi
. /run/test/brain.sh
