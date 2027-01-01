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
#include "architecture/utilities/bskLogging.h"
#include "common_messages/CompanySensorMsgPayload.h"

#include <stdint.h>

/*! @brief Accumulate the range samples received from the sensor. */
class Guidance : public SysModel
{
public:
    ReadFunctor<CompanySensorMsgPayload> sensorInMsg; //!< Range measurement
    double rangeSum = 0.0; //!< [m] Sum of range samples since reset

    /**
     * @brief Check the sensor connection and clear the running sum.
     * @param currentSimNanos [ns] Simulation time.
     */
    void Reset(uint64_t currentSimNanos) override
    {
        (void)currentSimNanos;
        if (!this->sensorInMsg.isLinked()) {
            this->bskLogger.bskError("Guidance.sensorInMsg must be connected.");
        }
        this->rangeSum = 0.0; // [m]
    }

    /**
     * @brief Read one range sample per task update.
     * @param currentSimNanos [ns] Simulation time.
     */
    void UpdateState(uint64_t currentSimNanos) override
    {
        (void)currentSimNanos;
        this->rangeSum += this->sensorInMsg().range;
    }

private:
    BSKLogger bskLogger;
};
