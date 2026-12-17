<?php
/**
 * Copyright (C) 2026 openmediavault-fancontrol contributors
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program. If not, see <http://www.gnu.org/licenses/>.
 */
class OMVRpcServiceFanControl extends \OMV\Rpc\ServiceAbstract
{
    const CONF = "/etc/fanctl.conf";

    public function getName()
    {
        return "FanControl";
    }

    public function initialize()
    {
        $this->registerMethod("getSettings");
        $this->registerMethod("setSettings");
        $this->registerMethod("getDashboard");
        $this->registerMethod("enumerateFans");
        $this->registerMethod("enumerateTempSensors");
    }

    public function getSettings($params, $context)
    {
        $this->validateMethodContext($context, [
            "role" => OMV_ROLE_ADMINISTRATOR
        ]);
        $db = \OMV\Config\Database::getInstance();
        $object = $db->get("conf.service.fancontrol");
        $result = $this->fillDefaults($object->getAssoc());
        $status = $this->getStatus();
        $result["currentrpm"] = is_null($status["rpm"]) ?
            "-" : sprintf("%d RPM", $status["rpm"]);
        $result["currentpwm"] = is_null($status["pwm"]) ?
            "-" : sprintf("%d %%", $status["pwm"]);
        $result["currenttemp"] = is_null($status["temp"]) ?
            "-" : sprintf("%d °C", $status["temp"]);
        $result["currentmode"] = $status["running"];
        $result["hardware"] = $status["present"] ?
            gettext("Fan detected") . ": " . $status["hardware"] :
            gettext("No fan detected");
        $result["activesensor"] = $status["activesensor"];
        return $result;
    }

    public function setSettings($params, $context)
    {
        $this->validateMethodContext($context, [
            "role" => OMV_ROLE_ADMINISTRATOR
        ]);
        $this->validateMethodParams($params, "rpc.fancontrol.setSettings");
        if ($params["temp_high"] <= $params["temp_low"]) {
            throw new \OMV\Exception(
                gettext("The upper temperature must be greater than the lower temperature."));
        }
        if ($params["speed_high"] < $params["speed_low"]) {
            throw new \OMV\Exception(
                gettext("The maximum speed must be greater than or equal to the minimum speed."));
        }
        $db = \OMV\Config\Database::getInstance();
        $object = $db->get("conf.service.fancontrol");
        $object->setAssoc($this->fillDefaults($params));
        $db->set($object);

        $this->writeConf($object);

        $cmd = new \OMV\System\Process("systemctl", "restart",
            "fanctl.service");
        $cmd->execute($output, $exitStatus);
        if (0 !== $exitStatus) {
            throw new \OMV\Exception(
                "Failed to restart fanctl.service: %s", implode(" ", $output));
        }
        // Give the daemon a moment to apply the new setting.
        sleep(1);
        return $this->getSettings($params, $context);
    }

    public function getDashboard($params, $context)
    {
        $this->validateMethodContext($context, [
            "role" => OMV_ROLE_EVERYONE
        ]);
        $status = $this->getStatus();
        return [
            [
                "title" => gettext("Fan speed"),
                "value" => is_null($status["rpm"]) ?
                    gettext("n/a") : sprintf("%d RPM", $status["rpm"])
            ],
            [
                "title" => gettext("CPU temp"),
                "value" => is_null($status["temp"]) ?
                    gettext("n/a") : sprintf("%d °C", $status["temp"])
            ],
            [
                "title" => gettext("PWM"),
                "value" => is_null($status["pwm"]) ?
                    gettext("n/a") : sprintf("%d %%", $status["pwm"])
            ],
            [
                "title" => gettext("Mode"),
                "value" => $status["running"]
            ]
        ];
    }

    public function enumerateFans($params, $context)
    {
        $this->validateMethodContext($context, [
            "role" => OMV_ROLE_ADMINISTRATOR
        ]);
        $result = [[
            "id" => "auto",
            "label" => gettext("Auto-detect (prefers pwmfan)")
        ]];
        $json = $this->runFanctl(["discover", "--json"]);
        if (is_array($json) && isset($json["fans"]) &&
                is_array($json["fans"])) {
            $labels = isset($json["fans_labels"]) &&
                is_array($json["fans_labels"]) ? $json["fans_labels"] : [];
            foreach ($json["fans"] as $fan) {
                if (!is_array($fan) || empty($fan["id"])) {
                    continue;
                }
                $id = $fan["id"];
                $label = isset($labels[$id]) ? $labels[$id] : $id;
                if (empty($fan["writable"])) {
                    $label .= " " . gettext("(read-only)");
                }
                $result[] = [
                    "id" => $id,
                    "label" => $label
                ];
            }
        }
        return $result;
    }

    public function enumerateTempSensors($params, $context)
    {
        $this->validateMethodContext($context, [
            "role" => OMV_ROLE_ADMINISTRATOR
        ]);
        $result = [[
            "id" => "auto",
            "label" => gettext("Auto-detect (CPU/SOC sensor preferred)")
        ]];
        $json = $this->runFanctl(["discover", "--json"]);
        if (is_array($json) && isset($json["sensors"]) &&
                is_array($json["sensors"])) {
            $labels = isset($json["sensors_labels"]) &&
                is_array($json["sensors_labels"]) ? $json["sensors_labels"] : [];
            foreach ($json["sensors"] as $sensor) {
                if (!is_array($sensor) || empty($sensor["id"])) {
                    continue;
                }
                $id = $sensor["id"];
                $label = isset($labels[$id]) ? $labels[$id] : $id;
                $result[] = [
                    "id" => $id,
                    "label" => $label
                ];
            }
        }
        return $result;
    }

    /**
     * Run the fanctl CLI with JSON output and decode the result.
     */
    private function runFanctl(array $args)
    {
        try {
            $cmd = new \OMV\System\Process("fanctl", $args);
            $cmd->execute($output, $exitStatus);
            $text = trim(implode("\n", $output));
            if ("" === $text) {
                return null;
            }
            $data = json_decode($text, true);
            return is_array($data) ? $data : null;
        } catch (\Throwable $e) {
            return null;
        }
    }

    /**
     * Read live fan and sensor information from fanctl.
     */
    private function getStatus()
    {
        $result = [
            "present" => false,
            "rpm" => null,
            "pwm" => null,
            "temp" => null,
            "running" => gettext("n/a"),
            "hardware" => "-",
            "activesensor" => "-"
        ];
        $json = $this->runFanctl(["status", "--json"]);
        if (!is_array($json)) {
            return $result;
        }
        if (!empty($json["fan_present"]) && isset($json["fan"]) &&
                is_array($json["fan"])) {
            $fan = $json["fan"];
            $result["present"] = true;
            $result["hardware"] = sprintf("%s (%s)",
                $fan["id"] ?? "-", $fan["path"] ?? "-");
            $result["rpm"] = isset($fan["rpm"]) ?
                (int)$fan["rpm"] : null;
            $result["pwm"] = isset($fan["pwm"]) ?
                (int)$fan["pwm"] : null;
        }
        if (!empty($json["sensor_present"]) && isset($json["sensor"]) &&
                is_array($json["sensor"])) {
            $sensor = $json["sensor"];
            if (isset($json["temp"])) {
                $result["temp"] = (int)$json["temp"];
            }
            $result["activesensor"] = sprintf("%s (%s)",
                $sensor["id"] ?? "-", $sensor["label"] ?? "-");
        }
        $mode = $json["active_mode"] ?? "";
        switch ($mode) {
            case "auto":
                $result["running"] = gettext("Automatic");
                break;
            case "manual":
                $result["running"] = gettext("Manual");
                break;
            case "stopped":
                $result["running"] = gettext("Stopped");
                break;
            case "firmware":
                $result["running"] = gettext("Firmware");
                break;
            default:
                $result["running"] = gettext("n/a");
                break;
        }
        return $result;
    }

    /**
     * Write the settings consumed by the fanctl service.
     */
    private function writeConf($object)
    {
        $sanitize = function ($value, $default) {
            $clean = preg_replace("/[^A-Za-z0-9_.,#\/:@+-]/", "",
                (string)$value);
            return "" === $clean ? $default : $clean;
        };
        $content = sprintf(
            "MODE=%s\nPERCENT=%d\nTEMP_LOW=%d\nTEMP_HIGH=%d\n" .
            "SPEED_LOW=%d\nSPEED_HIGH=%d\nINTERVAL=%d\n" .
            "FAN=%s\nTEMP_SOURCE=%s\n",
            $object->get("mode"), $object->get("percent"),
            $object->get("temp_low"), $object->get("temp_high"),
            $object->get("speed_low"), $object->get("speed_high"),
            $object->get("interval"),
            $sanitize($object->get("fan"), "auto"),
            $sanitize($object->get("temp_source"), "auto"));
        if (false === @file_put_contents(self::CONF, $content)) {
            throw new \OMV\Exception(
                "Failed to write the fan configuration file '%s'.", self::CONF);
        }
        @chmod(self::CONF, 0644);
    }

    /**
     * Fill in defaults for configuration objects created by older versions.
     */
    private function fillDefaults(array $data)
    {
        $defaults = [
            "mode" => "auto",
            "percent" => 50,
            "fan" => "auto",
            "temp_source" => "auto",
            "temp_low" => 50,
            "temp_high" => 80,
            "speed_low" => 30,
            "speed_high" => 100,
            "interval" => 5
        ];
        foreach ($defaults as $key => $value) {
            if (!array_key_exists($key, $data) || "" === $data[$key]) {
                $data[$key] = $value;
            }
        }
        return $data;
    }
}
