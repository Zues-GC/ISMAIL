import tkinter as tk
import math
import random


class Node:
    def __init__(self, x: int, y: int, data):
        self.x = x
        self.y = y
        self.data = data
        self.parent = None

    def __str__(self):
        return str(self.data)


class Graph:
    def __init__(self, nodes: [Node]):
        self.nodes = nodes
        self.adjacency_matrix = []
        for _ in self.nodes:
            row = []
            for _ in self.nodes:
                row.append(0)
            self.adjacency_matrix.append(row)

    def add_edge(self, index_1: int, index_2: int):
        self.adjacency_matrix[index_1][index_2] = 1
        self.adjacency_matrix[index_2][index_1] = 1

    def find_dijkstra_path(self, start: int, target_data) -> [Node]:
        for node in self.nodes:
            node.parent = None
        exploration = [self.nodes[start]]
        visited = []
        while len(exploration) > 0:
            current_node = exploration.pop(0)
            visited.append(current_node)

            if current_node.data == target_data:
                path = [current_node]
                while current_node.parent is not None:
                    path.insert(0, current_node.parent)
                    current_node = current_node.parent
                return path

            current_node_index = self.nodes.index(current_node)
            for adjacency_index in range(len(self.nodes)):
                if self.adjacency_matrix[current_node_index][adjacency_index] == 1:
                    adjacent_node = self.nodes[adjacency_index]
                    if not (adjacent_node in exploration or adjacent_node in visited):
                        adjacent_node.parent = current_node
                        exploration.append(adjacent_node)

    def find_path(self, start_node: Node, target_node: Node):
        for node in self.nodes:
            node.parent = None
        examine = [start_node]
        visited = []
        while len(examine) > 0:
            current_node = examine.pop(0)
            visited.append(current_node)
            if current_node == target_node:
                # Determine the correct path and return it
                path = []
                while current_node is not None:
                    path.append(current_node)
                    current_node = current_node.parent
                path.reverse()
                return path
            current_node_index = self.nodes.index(current_node)
            for adjacency_index in range(len(self.nodes)):
                if self.adjacency_matrix[current_node_index][adjacency_index] == 1:
                    adjacent_node = self.nodes[adjacency_index]
                    if adjacent_node not in examine and adjacent_node not in visited:
                        adjacent_node.parent = current_node
                        adjacent_node_distance = math.sqrt(math.pow(target_node.x - adjacent_node.x, 2) + math.pow(target_node.y - adjacent_node.y, 2))
                        # Use Insertion Sort to add adjacent_node to the examine list
                        index = 0
                        for examine_node in examine:
                            examine_distance = math.sqrt(math.pow(target_node.x - examine_node.x, 2) + math.pow(target_node.y - examine_node.y, 2))
                            if adjacent_node_distance <= examine_distance:
                                break
                            index += 1
                        if index == len(examine):
                            examine.append(adjacent_node)
                        else:
                            examine.insert(index, adjacent_node)


class PacManProgram:
    def move_piece(self, piece_list: [int], current_node: Node, move_node: Node):
        current_node_index = self.levels[self.current_level].nodes.index(current_node)
        move_node_index = self.levels[self.current_level].nodes.index(move_node)
        x_change = 0
        y_change = 0
        if current_node_index - 1 == move_node_index:
            x_change -= self.node_size
        elif current_node_index + 1 == move_node_index:
            x_change += self.node_size
        elif current_node_index - int(math.sqrt(len(self.levels[self.current_level].nodes))) == move_node_index:
            y_change -= self.node_size
        elif current_node_index + int(math.sqrt(len(self.levels[self.current_level].nodes))) == move_node_index:
            y_change += self.node_size
        for piece in piece_list:
            self.canvas.move(piece, x_change, y_change)

    def update_logic(self):
        self.update_counter += 1

        # Inky Logic
        if self.update_counter % 2 == 0:
            # Find the path for Inky and move them towards Pac-Man
            path = self.levels[self.current_level].find_path(self.inky_current_node, self.pac_man_current_node)
            if len(path) > 1:
                self.move_piece(self.inky_pieces, self.inky_current_node, path[1])
                self.inky_current_node = path[1]

        # Blinky Logic
        if self.update_counter % 3 == 0:
            # Find the path for Blinky and move them towards Pac-Man
            path = self.levels[self.current_level].find_path(self.blinky_current_node, self.pac_man_current_node)
            if len(path) > 1:
                self.move_piece(self.blinky_pieces, self.blinky_current_node, path[1])
                self.blinky_current_node = path[1]

        # Check Game Over for any of the ghosts
        if self.pac_man_current_node == self.inky_current_node or self.pac_man_current_node == self.blinky_current_node:
            game_over_label = tk.Label(self.window, text="GAME OVER!", font=("Consolas", 48), bg="#000000", fg="#FFFFFF")
            game_over_label.pack()
            self.playing = False

    def on_move(self, move_to_node: Node):
        self.move_piece(self.pac_man_pieces, self.pac_man_current_node, move_to_node)
        self.pac_man_current_node = move_to_node
        self.update_logic()

    def move_pac_man(self, event):
        if self.playing:
            pac_man_node_index = self.levels[self.current_level].nodes.index(self.pac_man_current_node)
            target_node_index = pac_man_node_index
            if event.keysym == "Left":
                target_node_index -= 1
            elif event.keysym == "Right":
                target_node_index += 1
            elif event.keysym == "Up":
                target_node_index -= int(math.sqrt(len(self.levels[self.current_level].nodes)))
            elif event.keysym == "Down":
                target_node_index += int(math.sqrt(len(self.levels[self.current_level].nodes)))
            if 0 <= target_node_index < len(self.levels[self.current_level].nodes):
                if self.levels[self.current_level].adjacency_matrix[pac_man_node_index][target_node_index] == 1:
                    self.on_move(self.levels[self.current_level].nodes[target_node_index])

    def generate_graph(self, graph_size: int, node_size: int) -> Graph:
        nodes = []
        for row in range(graph_size):
            for col in range(graph_size):
                nodes.append(Node(col * node_size, row * node_size, (row * graph_size) + col))
        graph = Graph(nodes)
        for row in range(graph_size):
            for col in range(graph_size):
                # Determine the up/left/right/down indexes and add edges in those directions if they are valid
                current_index = (row * graph_size) + col
                up_index = ((row - 1) * graph_size) + col
                down_index = ((row + 1) * graph_size) + col
                left_index = (row * graph_size) + col - 1
                right_index = (row * graph_size) + col + 1
                if 0 <= up_index < len(nodes) and random.randint(0, 100) <= 50:
                    graph.add_edge(current_index, up_index)
                if 0 <= down_index < len(nodes) and random.randint(0, 100) <= 50:
                    graph.add_edge(current_index, down_index)
                if 0 <= left_index < len(nodes) and random.randint(0, 100) <= 50 and col > 0:
                    graph.add_edge(current_index, left_index)
                if 0 <= right_index < len(nodes) and random.randint(0, 100) <= 50 and col < graph_size - 1:
                    graph.add_edge(current_index, right_index)
        return graph

    def __init__(self, graph_size: int, node_size: int):
        # Setup Game Variables
        self.playing = True
        self.graph_size = graph_size
        self.node_size = node_size
        self.update_counter = 0
        self.window = tk.Tk()
        self.window.title("Pac-Man")
        self.canvas = tk.Canvas(self.window, bg="#FFFFFF", width=(graph_size * node_size), height=(graph_size * node_size))
        self.canvas.pack()
        self.ovals = []

        # CHALLENGE 1
        # Instantiate and add two Graph objects to this levels list
        # - Replacing the current 'generate_graph' random Graph
        # Graph 1 should be a 4x4 Graph with a 'wall' (no edge) along the top and bottom Nodes
        # Graph 2 should be a 5x5 Graph with a 'wall' (no edge) along the 4 corners
        # - Give both Graphs' Nodes X/Y positions so they form a square
        # - E.g. this is how the 4x4 Graph should appear (using the indexes of the Nodes in the Graph to show their position)
        #   = The Node's X/Y position is the top-left corner of the rectangle in the Canvas
        #   = The Node's X + node_size/Y + node_size position is the bottom-right corner of the rectangle in the Canvas
        #   0   1   2   3
        #   4   5   6   7
        #   8   9   10  11
        #   12  13  14  15
        self.levels = [
            self.generate_graph(graph_size, node_size)
        ]
        self.current_level = 0

        # Draw the Graph/Walls
        for node in self.levels[self.current_level].nodes:
            self.ovals.append(self.canvas.create_rectangle(node.x, node.y, node.x + self.node_size, node.y + self.node_size, fill="#111155"))
        for node_index in range(len(self.levels[self.current_level].nodes)):
            for col_index in range(len(self.levels[self.current_level].nodes)):
                if self.levels[self.current_level].adjacency_matrix[node_index][col_index] == 0 and node_index != col_index:
                    current_node = self.levels[self.current_level].nodes[node_index]
                    not_adjacent_node = self.levels[self.current_level].nodes[col_index]
                    if node_index - 1 == col_index:
                        self.canvas.create_line(current_node.x, current_node.y, current_node.x, current_node.y + self.node_size, width=5, fill="#FFFFFF")
                    elif node_index + 1 == col_index:
                        self.canvas.create_line(not_adjacent_node.x, not_adjacent_node.y, not_adjacent_node.x, not_adjacent_node.y + self.node_size, width=5, fill="#FFFFFF")
                    elif node_index - math.sqrt(len(self.levels[self.current_level].nodes)) == col_index:
                        self.canvas.create_line(current_node.x, current_node.y, current_node.x + self.node_size, current_node.y, width=5, fill="#FFFFFF")
                    elif node_index + math.sqrt(len(self.levels[self.current_level].nodes)) == col_index:
                        self.canvas.create_line(current_node.x, current_node.y + self.node_size, current_node.x + self.node_size, current_node.y + self.node_size, width=5, fill="#FFFFFF")

        # Create the Game Objects
        self.pac_man_current_node = self.levels[self.current_level].nodes[0]
        self.pac_man_pieces = [
            self.canvas.create_arc(self.pac_man_current_node.x + 4, self.pac_man_current_node.y + 4, self.pac_man_current_node.x + self.node_size - 4, self.pac_man_current_node.y + self.node_size - 4, fill="#FFEC17", outline="#FFEC17", start=45, extent=270)
        ]
        self.inky_current_node = random.choice(self.levels[self.current_level].nodes)
        self.inky_pieces = [
            self.canvas.create_rectangle(self.inky_current_node.x + 10, self.inky_current_node.y + 12, self.inky_current_node.x + self.node_size - 10, self.inky_current_node.y + self.node_size - 10, fill="#00FFFF", outline="#00FFFF"),
            self.canvas.create_arc(self.inky_current_node.x + 10, self.inky_current_node.y + 5, self.inky_current_node.x + self.node_size - 10, self.inky_current_node.y + 25, fill="#00FFFF", outline="#00FFFF", start=0, extent=180),
            self.canvas.create_oval(self.inky_current_node.x + 15, self.inky_current_node.y + 10, self.inky_current_node.x + 18, self.inky_current_node.y + 22, fill="#FFFFFF", outline="#FFFFFF"),
            self.canvas.create_oval(self.inky_current_node.x + self.node_size - 18, self.inky_current_node.y + 10, self.inky_current_node.x + self.node_size - 15, self.inky_current_node.y + 22, fill="#FFFFFF", outline="#FFFFFF")
        ]
        self.blinky_current_node = random.choice(self.levels[self.current_level].nodes)
        self.blinky_pieces = [
            self.canvas.create_rectangle(self.blinky_current_node.x + 10, self.blinky_current_node.y + 12, self.blinky_current_node.x + self.node_size - 10, self.blinky_current_node.y + self.node_size - 10, fill="#FF0000", outline="#FF0000"),
            self.canvas.create_arc(self.blinky_current_node.x + 10, self.blinky_current_node.y + 5, self.blinky_current_node.x + self.node_size - 10, self.blinky_current_node.y + 25, fill="#FF0000", outline="#FF0000", start=0, extent=180),
            self.canvas.create_oval(self.blinky_current_node.x + 15, self.blinky_current_node.y + 10, self.blinky_current_node.x + 18, self.blinky_current_node.y + 22, fill="#FFFFFF", outline="#FFFFFF"),
            self.canvas.create_oval(self.blinky_current_node.x + self.node_size - 18, self.blinky_current_node.y + 10, self.blinky_current_node.x + self.node_size - 15, self.blinky_current_node.y + 22, fill="#FFFFFF", outline="#FFFFFF")
        ]

        # Bind movement to the key press
        self.window.bind("<KeyPress>", self.move_pac_man)

    def start(self):
        self.window.mainloop()


PacManProgram(6, 50).start()
