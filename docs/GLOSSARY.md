# Glossary

Short, plain definitions of the terms used in this project. Other documents link here the
first time a term appears.

| Term | Meaning |
|---|---|
| **3D bin packing (3D-BPP)** | Placing rectangular boxes into as few (or as cheap) containers as possible without overlap. |
| **3L-CVRP** | Capacitated Vehicle Routing Problem with 3D Loading constraints: routing and loading solved together. This project solves only the loading part for a fixed route. |
| **Heterogeneous fleet** | Vehicles of different sizes and costs are available (e.g. panel van, light truck, truck). |
| **Hard constraint** | A rule that must never be broken; a plan that breaks one is invalid. |
| **Soft constraint** | A rule that may be broken at a price; breaking it adds a penalty to the objective. |
| **LIFO (last in, first out)** | The parcel loaded last is unloaded first. Here: parcels for earlier stops must be closest to the door. |
| **Rehandling** | Moving another parcel out of the way in order to unload the current one. Counted as one rehandling per parcel that has to be moved. |
| **Support ratio** | Share of a parcel's base area that rests on the floor or on parcels directly below it. This project requires at least 80 % by default. |
| **CoG (centre of gravity)** | Weight-averaged centre of all parcels in a vehicle. A large deviation from the vehicle centre makes driving less stable. |
| **Extreme Points (EP)** | Candidate corner positions created next to already placed boxes; a new box is tried only at these points instead of everywhere. |
| **Heuristic** | A fast rule-of-thumb method that gives a good, but not guaranteed optimal, solution. |
| **Metaheuristic** | A general search strategy (e.g. genetic algorithm, simulated annealing) that repeatedly calls a heuristic and steers it toward better solutions. |
| **BRKGA** | Biased Random-Key Genetic Algorithm: each solution is a vector of random numbers that a decoder turns into a packing order and orientations. |
| **Simulated annealing (SA)** | Local search that sometimes accepts worse solutions, less often as a "temperature" decreases, to escape local optima. |
| **Exact method** | A method that proves optimality (here: a CP-SAT constraint programming model). Only practical for small instances. |
| **CP-SAT** | Google OR-Tools' constraint-programming / SAT-based solver for integer models. |
| **Optimality gap** | How far a solution is from the best possible: `(heuristic − optimal) / optimal`. |
| **KPI** | Key performance indicator, e.g. volume utilisation, number of vehicles, cost, rehandling count. |
| **Seed** | Starting number for the random generator; the same seed reproduces the same data and runs. |
| **Validator** | Independent module that checks every hard constraint of a plan and lists all violations; the algorithms are judged by it. |
| **Load on top** | Weight resting on a parcel's top face, including weight passed down through parcels stacked higher up. |
| **Monetised objective** | Objective in which every term is converted to money (TL), so the weights have a real-world meaning. |
| **JSON Schema** | Machine-readable description of a JSON file's structure; lets other programs validate input/output without Python. |
| **First-fit** | Put each item in the first position (or container) where it fits, without comparing alternatives. Used here as the baseline. |
| **Projection (of an extreme point)** | Sliding a candidate corner backwards along an axis until it touches a box or a wall, so no gap is left behind it. |
| **Merit function** | The score a constructive heuristic uses to choose among feasible positions. |
| **Wall building** | Filling a container in layers across its full width and height before moving further towards the door. |
| **Fleet (selection)** | Choosing how many vehicles of each type to send; here the cheapest combination that can actually be packed. |
| **Lower bound** | A value the true optimum can never beat; e.g. total parcel volume ÷ vehicle volume is a lower bound on the number of vehicles. |
| **Fill (factor)** | Assumed achievable share of a vehicle's volume that can be used; 1.0 means "as if parcels were liquid". |
| **Feasibility cut** | A quick test that rules out options that can never work, before spending time on them. |
| **Feedback loop** | Try a decision, measure what happened, adjust the next decision (here: fleet → pack → lower fill → next fleet). |
| **Decoder** | The function that turns a metaheuristic's abstract solution (here a vector of random keys) into a concrete loading plan. |
| **Random keys** | A solution encoded as numbers in [0, 1); sorting them gives an order. Any vector is valid, so crossover/mutation never create infeasible solutions. |
| **Elitism** | Always keeping the best solutions found so far in the next generation, so the best result can never get worse. |
| **Neighbourhood move** | A small change to a solution (e.g. swap two parcels in the loading order) used by local search such as SA. |
| **Temperature (SA)** | Controls how often SA accepts a worse solution; high at the start (exploration), low at the end (refinement). |
| **Evaluation budget** | The number of decoder calls a search may make; used instead of seconds so results are reproducible on any machine. |
| **Reified constraint** | A constraint linked to a Boolean variable that is true exactly when the constraint holds (e.g. b ⇔ x_i + l_i ≤ x_j); lets a solver reason about "which side" of each other two boxes are. |
| **Solver bound** | A value the solver has proven no solution can beat; when it equals the best solution found, that solution is proven optimal. |
| **Tight instance** | An instance where the parcels take a large share of the vehicle volume, so packing quality decides how many vehicles are needed. |
| **Benchmark (instance set)** | Published test problems that many studies solve, so methods can be compared on the same data (here Bischoff & Ratcliff 1995, from OR-Library). |
| **Volume utilisation** | Loaded parcel volume ÷ vehicle (container) volume. |
| **Difficulty level** | A recipe for generating instances of a certain size and tightness (easy / medium / hard). |
