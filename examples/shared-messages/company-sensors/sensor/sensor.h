/*
 ISC License

 Copyright (c) 2027, Autonomous Vehicle Systems Lab, University of Colorado at Boulder

 Permission to use, copy, modify, and/or distribute this software for any
 purpose with or without fee is hereby granted, provided that the above
 copyright notice and this permission notice appear in all copies.

 THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
 WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
 MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
 ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
 WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
 ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
 OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

 */

#pragma once

#include "architecture/_GeneralModuleFiles/sys_model.h"
#include "architecture/messaging/messaging.h"
#include "architecture/utilities/macroDefinitions.h"
#include "common_messages/CompanySensorMsgPayload.h"

#include <stdint.h>

/*! @brief Publish the range to a target receding at constant speed. */
class Sensor : public SysModel
{
public:
    Message<CompanySensorMsgPayload> sensorOutMsg; //!< Range measurement

    /**
     * @brief Write the current range to the shared message.
     * @param currentSimNanos [ns] Simulation time.
     */
    void UpdateState(uint64_t currentSimNanos) override
    {
        constexpr double initialRange = 3.0; // [m]
        constexpr double rangeRate = 2.0;    // [m/s]
        CompanySensorMsgPayload sample{};
        sample.range = initialRange + rangeRate * epochSeconds(currentSimNanos);
        this->sensorOutMsg.write(&sample, this->moduleID, currentSimNanos);
    }
};
