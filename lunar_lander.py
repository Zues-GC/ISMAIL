import random

from engine import *


# Game Objects
window = Window(1280, 720, 0, "Lunar Lander")
background = Sprite(2000, 2000, 0, 0, 0, 0, 0, image_path="assets/images/background.png")
lander = Sprite(100, 92, 0, 0, 0, 160, 200, image_path="assets/images/lunar_lander.png")
start_platform = Sprite(230, 43, 0, 0, 0, 100, 332, image_path="assets/images/start_platform.png")
goal_platform = Sprite(230, 43, 0, 0, 0, 1668, 1123, image_path="assets/images/goal_platform.png")
fuel_bar = HealthBar(640, 40, 0, 255, 0, 255, 255, 255, 10, 10, 100)
walls = [
    Sprite(400, 400, 0, 0, 0, 0, 377, image_path="assets/images/platform_square.png"),
    Sprite(400, 400, 0, 0, 0, 772, 377, image_path="assets/images/platform_square.png"),
    Sprite(400, 132, 0, 0, 0, 1172, 377, image_path="assets/images/platform_horizontal.png"),
    Sprite(400, 132, 0, 0, 0, 1572, 377, image_path="assets/images/platform_horizontal.png"),
    Sprite(400, 132, 0, 0, 0, 1972, 377, image_path="assets/images/platform_horizontal.png"),
    Sprite(132, 400, 0, 0, 0, 1040, 765, image_path="assets/images/platform_vertical.png"),
    Sprite(400, 132, 0, 0, 0, 378, 1161, image_path="assets/images/platform_horizontal.png"),
    Sprite(400, 132, 0, 0, 0, 778, 1161, image_path="assets/images/platform_horizontal.png"),
    Sprite(400, 132, 0, 0, 0, 0, 1861, image_path="assets/images/platform_horizontal.png"),
    Sprite(400, 132, 0, 0, 0, 400, 1861, image_path="assets/images/platform_horizontal.png"),
    Sprite(400, 132, 0, 0, 0, 800, 1861, image_path="assets/images/platform_horizontal.png"),
    Sprite(400, 132, 0, 0, 0, 1200, 1861, image_path="assets/images/platform_horizontal.png"),
    Sprite(400, 132, 0, 0, 0, 1600, 1861, image_path="assets/images/platform_horizontal.png"),
    Sprite(400, 132, 0, 0, 0, 1600, 1161, image_path="assets/images/platform_horizontal.png")
]
fuel = [
    Sprite(100, 140, 0, 0, 0, 500, 1530, image_path="assets/images/fuel.png")
]
game_objects = [background]
game_objects.extend(walls)
game_objects.extend([start_platform, goal_platform, lander, fuel_bar])


# Function for Losing the Game
def end_game():
    print("YOU LOSE...")
    pygame.quit()
    quit(0)


# Function for Winning the Game
def win_game():
    print("YOU WIN!")
    pygame.quit()
    quit(0)


# Thrust for lander movement and fuel usage
thrust = Vector(0, 0)


while True:
    # Input
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            pygame.quit()
            quit(0)

    # Update
    dt = window.get_dt()
    lander.add_acceleration(Vector(0, 200))
    lander.update(dt)
    lander.update_animation(dt)
    if thrust.x != 0 or thrust.y != 0:
        fuel_bar.change_health(-2 * dt)
    for canister in fuel:
        if Sprite.does_collide(lander, canister):
            fuel_bar.change_health(20)
            fuel.remove(canister)
            break
    if Sprite.does_collide(lander, start_platform):
        if abs(lander.velocity.x) > 200 or abs(lander.velocity.y) > 200:
            end_game()
            break
        lander.update(-dt)
        lander.velocity.y = 0
    for wall in walls:
        if Sprite.does_collide(lander, wall):
            end_game()
            break

    # Render
    window.clear()
    for game_object in game_objects:
        window.draw(game_object)
    for canister in fuel:
        window.draw(canister)
    window.swap_buffers()
