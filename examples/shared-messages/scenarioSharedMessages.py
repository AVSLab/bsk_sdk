#
#  ISC License
#
#  Copyright (c) 2027, Autonomous Vehicle Systems Lab, University of Colorado at Boulder
#
#  Permission to use, copy, modify, and/or distribute this software for any
#  purpose with or without fee is hereby granted, provided that the above
#  copyright notice and this permission notice appear in all copies.
#
#  THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
#  WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
#  MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
#  ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
#  WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
#  ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
#  OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
#

"""Connect two independently built Basilisk modules through a shared message."""

from Basilisk.utilities import SimulationBaseClass, macros
from company_gnc import Guidance
from company_sensors import Sensor


def run() -> dict[str, object]:
    """Return the recorded ranges, sample times and sum computed by guidance."""
    simulation = SimulationBaseClass.SimBaseClass()
    process = simulation.CreateNewProcess("rangeProcess")
    period = macros.sec2nano(1.0)  # [ns]
    process.addTask(simulation.CreateNewTask("rangeTask", period))

    sensor = Sensor()
    sensor.ModelTag = "rangeSensor"
    guidance = Guidance()
    guidance.ModelTag = "guidance"
    guidance.sensorInMsg.subscribeTo(sensor.sensorOutMsg)
    recorder = sensor.sensorOutMsg.recorder()

    # Publish each sample before guidance and the recorder read it.
    simulation.AddModelToTask("rangeTask", sensor, 3)
    simulation.AddModelToTask("rangeTask", guidance, 2)
    simulation.AddModelToTask("rangeTask", recorder, 1)
    simulation.InitializeSimulation()
    simulation.ConfigureStopTime(2 * period)
    simulation.ExecuteSimulation()

    return {
        "ranges": [float(value) for value in recorder.range],  # [m]
        "times": [int(value) for value in recorder.times()],  # [ns]
        "rangeSum": guidance.rangeSum,  # [m]
    }


if __name__ == "__main__":
    result = run()
    print("Measured ranges [m]", result["ranges"])
    print("Guidance sum [m]", result["rangeSum"])
