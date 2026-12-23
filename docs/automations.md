# Example automations

A few starting points. Replace the entity IDs with your own: a family member called Avery gets
`sensor.avery_points_today`, and so on (see [Entities](integration.md#entities)). For ready-made
automations you can import, see [Blueprints](blueprints.md).

## Announce when all of a kid's chores are done

```yaml
automation:
  - alias: "Announce when Avery's chores are done"
    trigger:
      - platform: state
        entity_id: sensor.avery_chores_remaining_today
        to: "0"
    condition:
      - condition: numeric_state
        entity_id: sensor.avery_points_today
        above: 0
    action:
      - service: tts.speak
        target:
          entity_id: tts.living_room
        data:
          message: "Avery finished all their chores today!"
```

## Flash the lights 10 minutes before an event

```yaml
automation:
  - alias: "Flash lights before calendar events"
    trigger:
      - platform: calendar
        event: start
        entity_id: calendar.family
        offset: "-00:10:00"
    action:
      - service: light.turn_on
        target:
          entity_id: light.kitchen
        data:
          flash: short
```

## Add a chore when the dishwasher finishes

`todo.family` holds the chores for **Anyone**. The chore gets the integration's **Points for new
chores** (5 unless you change it).

```yaml
automation:
  - alias: "Unload dishwasher chore"
    trigger:
      - platform: state
        entity_id: sensor.dishwasher
        to: "Run finished"
    action:
      - service: todo.add_item
        target:
          entity_id: todo.family
        data:
          item: "Unload the dishwasher"
```

## Unlock something after 20 points

```yaml
automation:
  - alias: "Unlock the tablet after 20 points"
    trigger:
      - platform: numeric_state
        entity_id: sensor.avery_points_today
        above: 19
    action:
      - service: switch.turn_on
        target:
          entity_id: switch.avery_tablet_time
```

## React to anything else Kinwall does

Every change Kinwall pushes also fires an event, such as `kinwall_chore_completed` or
`kinwall_reward_given` (see [Events](integration.md#events)):

```yaml
automation:
  - alias: "Chime when a chore is done"
    trigger:
      - platform: event
        event_type: kinwall_chore_completed
    action:
      - service: media_player.play_media
        target:
          entity_id: media_player.kitchen
        data:
          media_content_id: media-source://media_source/local/chime.mp3
          media_content_type: music
```
