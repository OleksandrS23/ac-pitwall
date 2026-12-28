-- Pitwall: sends what only the game of the driver knows (tyres, brakes, fuel, damage) to the friends' page.
-- Custom Shaders Patch downloads this from the page when somebody joins, and runs it until they leave. It only reads the own
-- car, four times a second, and changes nothing in the game. pitwall/friends.py fills in the words between the @.

local url, slot, key = '@URL@', @SLOT@, '@KEY@'
local since, wait, busy, waited = 0, 3, false, 0

local CAR = { 'fuel', 'maxFuel', 'fuelPerLap', 'engineLifeLeft', 'gearboxDamage', 'waterTemperature', 'oilTemperature', 'gas', 'brake', 'clutch', 'steer', 'steerLock', 'rpm', 'rpmLimiter',
  'turboBoost', 'absMode', 'absModes', 'absInAction', 'tractionControlMode', 'tractionControlModes', 'tractionControlInAction', 'brakeBias', 'drsPresent', 'drsAvailable', 'drsActive',
  'kersPresent', 'kersCharge', 'isLapValid', 'wheelsOutside', 'manualPitsSpeedLimiterEnabled' }
local WHEEL = { 'tyreCoreTemperature', 'tyreInsideTemperature', 'tyreMiddleTemperature', 'tyreOutsideTemperature', 'tyreOptimumTemperature', 'tyrePressure', 'tyreWear', 'tyreFlatSpot',
  'discTemperature', 'suspensionDamage', 'isBlown' }

-- not every version of the patch, and not every car, has every value: one that is missing is left out
local function read(from, name)
  local ok, v = pcall(function() return from[name] end)
  if not ok then return nil end
  if type(v) == 'boolean' then return tostring(v) end
  if type(v) ~= 'number' or v ~= v or math.abs(v) > 1e6 then return nil end
  return string.format('%.3f', v)
end

local function pack(from, names)
  local out = {}
  for _, name in ipairs(names) do
    local v = read(from, name)
    if v then out[#out + 1] = string.format('"%s":%s', name, v) end
  end
  return out
end

local function report(car)
  local own, wheels = pack(car, CAR), {}
  for i = 0, 3 do wheels[i + 1] = '{' .. table.concat(pack(car.wheels[i], WHEEL), ',') .. '}' end
  local ok, g = pcall(function() return string.format('"gx":%.2f,"gz":%.2f', car.acceleration.x, car.acceleration.z) end)
  if ok then own[#own + 1] = g end
  for i, zone in ipairs({ 'front', 'rear', 'left', 'right' }) do
    local fine, v = pcall(function() return string.format('"%s":%.1f', zone, car.damage[i - 1]) end)
    if fine then own[#own + 1] = v end
  end
  return string.format('{"slot":%d,"key":"%s","car":{%s},"wheels":[%s]}', slot, key, table.concat(own, ','), table.concat(wheels, ','))
end

function script.update(dt)
  since, waited = since + dt, waited + dt
  if busy and waited > 15 then busy = false end -- an answer that never came
  if busy or since < wait then return end
  since = 0
  local car, sim = ac.getCar(0), ac.getSim()
  if not car or not sim or sim.isReplayActive then return end
  busy, waited = true, 0
  web.post(url, { ['Content-Type'] = 'application/json', ['X-Pitwall'] = '1' }, report(car), function(err, response)
    busy = false
    -- turned off, or the page is not there: ask again now and then, without a fuss
    wait = not err and response and response.status == 200 and 0.25 or 20
  end)
end

pcall(function() ac.setMessage('Pitwall', '@HELLO@') end)
