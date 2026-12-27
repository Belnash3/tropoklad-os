import QtQuick
import QtTest
import "../../src/desktop/pet"

Item {
    width: 400
    height: 200
    Gauges { id: board; px: 4; width: 36 * px }
    TestCase {
        name: "Gauges"
        when: windowShown
        function init() {
            board.ids = [];
            board.picked = "";
            board.laptop = false;
        }
        function test_nothing_to_show() {          // службы датчиков здесь нет: ни прочерков, ни пустой рамки
            compare(board.lines, 0);
            verify(!board.visible);
        }
        function test_any_number_of_the_card() {
            board.ids = ["gpu/all/usage", "gpu/gpu\\d+/name", "gpu/gpu3/usage", "gpu/gpu3/temperature"];
            compare(board.gpus, ["gpu3"]);
            compare(board.gpu, "gpu3");
            board.ids = ["cpu/all/usage"];
            compare(board.gpu, "");
        }
        function test_two_cards() {
            board.ids = ["gpu/gpu1/usage", "gpu/gpu0/usage"];
            compare(board.gpu, "");                // пока не знаем, у какой больше памяти, не показываем никакую
            const cards = [{ name: "gpu0", size: 16e9 }, { name: "gpu1", size: NaN }];
            compare(board.best(cards), "gpu0");
            compare(board.best(cards.reverse()), "gpu0");
            board.laptop = true;
            compare(board.best(cards), "gpu1");    // большую на ноутбуке не будим
        }
        function test_disks() {
            const sata = "lmsensors/drivetemp-scsi-0-0/temp1", nvme = "lmsensors/nvme-pci-0400/temp1";
            const rest = ["lmsensors/nvme-pci-0400/temp2", "lmsensors/nvme-pci-0400", "lmsensors/iwlwifi_1-virtual-0/temp1"];
            compare(board.drives(rest.concat(sata, nvme)), [nvme]);
            compare(board.drives(rest.concat(sata)), [sata]);
            compare(board.drives(rest), []);
        }
    }
}
