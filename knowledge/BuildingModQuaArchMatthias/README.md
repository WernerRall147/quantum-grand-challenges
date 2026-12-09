# Building the Modern Quantum Architecture: notes

Matthias Troyer's lecture series for Microsoft Quantum is the source of the evaluator's
utility-scale framework: the filters F1 to F5, with Hoefler, Häner and Troyer,
[arXiv:2307.00523](https://arxiv.org/abs/2307.00523), and the Part 6 cost model, which the
evaluator does not apply yet.

The parts, their titles, dates and links are listed in
[website/data/troyerAssessment.json](../../website/data/troyerAssessment.json), which owns
them. [agents/tests/test_evaluator_smoke.py](../../agents/tests/test_evaluator_smoke.py) holds
that list to the [published listing](https://quantum.microsoft.com/en-us/insights/industry-insights/quantum-architecture-series)
and holds the table in the [README](../../README.md) to that list. When a part is published,
add it to `PUBLISHED_LECTURES` in the test first, then to the data and the README.

These notes were written on 2026-11-25 from the written companion to each lecture (the "Read
more" article on the listing), not from the videos, and from the v1 PDF of the paper described
at the end. Every figure below is the lecturer's or the authors' own, often illustrative or
projected; none is a result of this repository. The screenshots in this folder are slides from
the early lectures: the definition of utility scale, the classical and quantum stacks,
computational complexity, small-data problems, and the hybrid platform.

## The argument in brief

- Utility scale is economic: the value of the problem solved must exceed the cost of the
  quantum computation (Parts 1 and 6).
- Advantage needs small data, a super-polynomial speedup and a crossover reached in a practical
  time, which points to simulation in chemistry and materials (Parts 1 and 7).
- A quantum computer is architected like another cloud accelerator, and a quantum ISA hides the
  qubit type and the error-correcting code (Parts 2, 4 and 10).
- Resource estimation turns an algorithm into a machine specification, and its answer is a
  space-time trade-off rather than one number (Part 3).
- At scale the bottleneck is the volume of control and readout, which belongs in specialized
  hardware next to the qubits, as in a network PHY (Parts 5 and 10).
- Utility needs many logical qubits with very low error rates, so errors must be corrected
  during the computation (Part 9).
- Responsible use means migrating to post-quantum cryptography now, screening applications and
  knowing the customer (Part 8).

## Lecture by lecture

### Part 1: Utility-scale quantum applications

Source: [aka.ms/MTLI1](https://aka.ms/MTLI1).

- Quantum operations are slower than classical ones and loading data is hard, so a quantum
  computer loses on small problems and wins only beyond a problem-dependent crossover, which must
  be reached in a feasible time. That favours small-data problems with a super-polynomial
  speedup; the highest-impact application known is simulation of molecules and materials.
- Cost of chemistry methods as accuracy rises: classical force fields scale linearly, density
  functional theory (DFT) cubically, coupled cluster as the fifth to seventh power, and the exact
  solution exponentially.
- The platform is hybrid: AI for speed, HPC for scale, quantum for accuracy. His example is
  Microsoft and PNNL's AI screening of over 32 million battery candidates down to 800 in under a
  week, after which PNNL synthesized and tested one material in under nine months. Quantum's
  projected role is to generate accurate training data where classical methods fall short.
- Here: this is the reasoning behind filters F1 to F5.

### Part 2: Utility-scale quantum architecture

Source: [aka.ms/MTLI2](https://aka.ms/MTLI2), "Quantum Meets the Cloud: The Next Accelerator in
the Stack".

- Quantum computers will sit in datacenters as accelerators, like GPUs and FPGAs. Small data and
  slow clocks make modest demands on bandwidth and latency, so standard datacenter architecture
  suffices.
- A program flows down a stack that mirrors the classical one: a high-level language such as Q#,
  QIR, an executable issuing quantum and classical instructions, logical-qubit operations of an
  error-correcting code (the analogue of microcode), physical-qubit operations, and control and
  measurement signals.
- The accelerator has three parts. The quantum OS and driver configure the machine, compile for
  it, allocate qubits and schedule. The quantum engine calibrates the qubits and, through the
  Qubit Virtualization System, translates logical into physical operations, runs error
  correction and returns logical measurements. The quantum plane holds the qubits and their
  analog controls.
- Here: the hardware kernels are compiled to QIR for Azure Quantum, and the evaluator treats
  quantum as one Azure accelerator beside HPC and AI/ML.

### Part 3: Quantum Resource Estimation

Source: [aka.ms/MTLI3](https://aka.ms/MTLI3).

- Resource estimation compiles a program to the ISA, profiles its logical resources, sets the
  logical error rate the algorithm needs, picks physical parameters, an error-correcting code and
  a distance, and prices logical operations with bottom-up models instead of simulating pulses.
  The output is physical qubits and runtime. The method is Beverland et al.,
  [arXiv:2211.07629](https://arxiv.org/abs/2211.07629).
- There is no single right answer. In his example, a quench of an Ising model, about 100,000
  physical qubits take about 4 hours and 400,000 take under 15 minutes; the article does not
  state the qubit model or code behind the figure.
- The same tool answers design questions: surface code or quantum LDPC code for a qubit type and
  application, and whether ten times better fidelity, which might halve the qubit count, is
  cheaper than more qubits.
- Here: [tooling/generate_estimates.py](../../tooling/generate_estimates.py) runs this kind of
  estimate and publishes each problem's Pareto frontier to
  [website/data/paretoFrontiers.json](../../website/data/paretoFrontiers.json). Any single point
  on a frontier, including the one the methodology paper reports, is one choice on the trade-off,
  not the answer.

### Part 4: High-performance quantum computing

Source: [aka.ms/MTLI4](https://aka.ms/MTLI4).

- Volatile memory and constant error correction notwithstanding, the architecture is familiar:
  memory, registers and special-purpose units.
- A quantum ISA hides the qubit modality and the code, so the same program runs on ions,
  superconducting qubits or neutral atoms.
- Optimizing circuits is NP-hard. Speed comes, as in classical HPC, from optimized library
  kernels (adders, data loading, Fourier transforms, simulation routines) and from auto-tuning
  over many variants.
- Parallelism applies at every level: gates on disjoint qubits, independent subroutines marked
  as in OpenMP, and processors coordinated with quantum MPI
  ([arXiv:2105.01109](https://arxiv.org/abs/2105.01109)), which teleports states because they
  cannot be copied. Modular machines have NUMA-like locality.
- Here: generated Q# should call library operations, such as those indexed in
  [libs/](../../libs), rather than hand-built circuits.

### Part 5: Scalable quantum architecture

Source: [aka.ms/MTLI5](https://aka.ms/MTLI5), "Trade-offs on the Path to Utility Scale".

- The hard part at scale is the volume of control and measurement, not only the qubits.
- His worked example: 1,000 logical qubits at a logical clock of 1 to 100 kHz issue 10⁴ to 10⁷
  logical instructions per second. In the surface code a CNOT becomes four joint measurements
  plus Pauli corrections, which are tracked in software, so 10⁵ to 10⁸ logical measurements per
  second reach the quantum engine. A quantum ISA above the code hides this from programs.
- Error correction multiplies the load, 100 to 1,000 times in space and 10 to 100 times in time:
  10⁹ to 10¹³ physical control instructions and 10⁸ to 10¹³ measurements per second. Software
  cannot keep up, so this runs in hardware.
- At millikelvin temperatures the power budget is milliwatts, so processing 10¹¹ to 10¹³ results
  per second inside the cryostat would need a few femtojoules per measurement. Analog readout is
  therefore sent out to room temperature, and only logical operations, 10⁶ to 10⁸ per second, are
  sent in, to be expanded by cryogenic control. This is why some roadmaps split a machine into
  modules: control and readout do not scale, not only the qubits.
- Here: resource estimates stop at physical qubits and runtime. They say nothing about whether a
  machine of that size can be controlled and read out.

### Part 6: Balancing the Cost of Utility-Scale Quantum Computing

Source: [aka.ms/MTLI6](https://aka.ms/MTLI6).

- If utility means value above cost, cost is an architectural constraint.
- The cheapest savings come from the problem: effective models reduce a cuprate superconductor
  to one copper-oxide layer, one orbital per copper atom, the Hubbard model and then spin models.
  Start simple and add detail only when needed.
- Dynamics, where spins map onto qubits and many samples are drawn, and energies by phase
  estimation, repeated over many configurations of a reaction network, differ greatly in logical
  cycles.
- Cost is runtime times a cost per module-hour that amortizes building and operating the
  machine, illustrated at about $500 to $2,000 per module-hour; he calls these illustrative round
  numbers, not prices. Clock speed and modularity dominate: the same chemistry calculation might
  cost tens of thousands of dollars on a fast, compact machine or millions on a slower or
  modular one.
- Here: problem 01 is his effective-model example. The evaluator does not apply this model yet;
  see the open items below.

### Part 7: High Accuracy Simulations with Utility-Scale Quantum Computing

Source: [aka.ms/MTLI7](https://aka.ms/MTLI7).

- Reaction rates depend on barrier heights, so accuracy decides which pathway and products are
  predicted, and a low-accuracy method can predict the wrong major product.
- DFT treats electrons as essentially independent and coupled cluster captures limited
  entanglement. Full configuration interaction (FCI) captures all correlation in the active
  space, but its classical cost grows exponentially, past $1 million as the number of orbitals
  approaches 30. He projects, citing IEEE Spectrum, that a quantum computer could reach higher
  accuracy for thousands of dollars; that is a projection for future fault-tolerant machines.
- Methods are combined as a funnel: DFT for more than a million rates, coupled cluster for
  several thousand, FCI for dozens, and a quantum computer for several.
- The workflow: structure, classical orbitals, active space, Hamiltonian, a classical
  approximation to decide whether quantum treatment is needed, qubit mapping, resource
  estimation, state preparation, time evolution and phase estimation, then the result embedded
  back for thermodynamics and kinetics. Resource estimation is in the QDK, and the open-source
  [QDK for chemistry](https://github.com/microsoft/qdk-chemistry) covers the workflow.
- Here: the "is quantum needed" step is filter F6, the router's split of electronic structure
  into class 1 and class 2 (Mörchen et al., [arXiv:2409.08910](https://arxiv.org/abs/2409.08910)).
  The phase-estimation problems (01, 02, 07, 14 and 17) follow this workflow at toy scale.

### Part 8: Responsible Computing with Utility-Scale Quantum

Source: [aka.ms/MTLI8](https://aka.ms/MTLI8), with [arXiv:2403.02921](https://arxiv.org/abs/2403.02921).

- The main risk is cryptanalysis. Symmetric cryptography survives while keys stay secret; RSA
  and elliptic-curve public-key cryptography fall to Shor's algorithm, and data harvested today
  can be decrypted later. NIST has standardized post-quantum cryptography, and the time to
  deploy it is now. He notes a United States milestone of 2030 for migrating critical government
  systems and that Microsoft is accelerating its own timeline: its
  [post of 2026-06-30](https://www.microsoft.com/en-us/security/blog/2026/06/30/microsoft-advances-quantum-safe-security-as-the-risk-timeline-shifts/)
  sets the goal of moving its products and services to post-quantum cryptography by 2029.
- Microsoft is adding a layer to its quantum operating system to screen applications and detect
  malicious use, such as breaking cryptography.
- Dual use in chemistry, materials and drugs is not specific to quantum computing, since AI and
  HPC share it, so it calls for knowing the customer and a responsible computing framework built
  with governments, industry, academia and civil society. He points to the OECD's 2026
  Recommendation on the Responsible Development and Use of Quantum Technologies, and to UNESCO
  and the ITU.
- Here: problem 09 (Shor) and the evaluator's guidance on post-quantum migration, which states
  Microsoft's 2029 target.

### Part 9: Logical Qubits for Utility Scale

Source: [LinkedIn article](https://www.linkedin.com/pulse/logical-qubits-utility-scale-matthias-troyer-lqpie).

- His targets: baseline utility needs hundreds of logical qubits with error rates of 10⁻⁹ or
  less; transformative machines need more than a thousand at 10⁻¹² or better, and chemistry
  simulations need thousands below 10⁻¹².
- Better physical qubits, error mitigation, or detecting errors and repeating the run are not
  enough. Errors must be corrected during the computation.
- A primer: a repetition code lowers the error rate from p to 3p²; syndromes detect errors without
  reading the data; measuring a syndrome turns a small analog error into either none or a
  discrete error that can be corrected. Phase errors need correcting too, as in the nine-qubit
  Bacon-Shor code. LDPC codes make better logical qubits than surface codes, at the cost of more
  complex gates.
- The code distance sets the logical error rate, and a given set of physical qubits can make a
  few very good logical qubits or dozens of average ones.
- Logical qubits have five capabilities of growing difficulty, from a
  [paper with Chetan Nayak and John Martinis](https://quantum.microsoft.com/en-us/insights/blogs/scalable-logical-qubits):
  preparation and measurement, memory, Clifford gates, non-Clifford rotations, and control flow
  conditioned on measurements, which needs error correction in real time.
- Here: problem 16 is the repetition code at toy scale. The repository's estimates use a total
  error budget per run of a toy instance (methodology paper, Section 4.4), which is not the
  per-operation logical error rate these targets describe. Do not compare the two.

### Part 10: From Cloud to Microarchitecture of Utility-Scale Quantum

Source: [LinkedIn article](https://www.linkedin.com/pulse/from-cloud-microarchitecture-utility-scale-quantum-matthias-troyer-gbcdc).

- HPC has already moved from scalar to vector, massively parallel and GPU machines. Quantum is
  another such shift, and apart from the qubits the stack stays the same.
- People increasingly work with computers through AI agents, and he expects most quantum
  computers to be programmed by AI by the time utility scale arrives.
- A quantum computer is an accelerator behind a classical frontend that handles configuration,
  users and jobs.
- Efficiency drives specialization in the microarchitecture, as with classical memory and
  arithmetic units: magic-state factories, denser quantum memory and specialized logic units.
- Control and readout resemble the PHY layer of a high-speed network, an observation he credits
  to Torsten Hoefler. Logical operations are encoded and expanded into pulses; readout is
  amplified, digitized, classified and corrected for crosstalk before decoding. The answer is
  specialized signal processing integrated next to the analog hardware, not tight coupling to
  HPC.
- The hardest remaining problem is control at scale, around a trillion individually tuned
  control signals per second, and it needs a breakthrough comparable to the digital integrated
  circuit.
- Here: the evaluator is an AI agent of the kind he describes, placed in front of the choice
  between quantum, HPC and AI/ML.

## Hoefler and Troyer, "Quantum computers will not be that different"

[arXiv:2609.19639v1](https://arxiv.org/abs/2609.19639), submitted 2026-09-17, subtitled "A
blueprint for quantum computer architecture at scale". Part 10 cites it, and Troyer's
[IEEE Quantum Week 2026 keynote](https://video.computer.org/qce2026/key10-hall-g-91826.mp4.html)
in Toronto took up the same question. Its thesis is that utility-scale architecture is mainly a
cost-performance problem across a coupled quantum-classical system. It states six principles,
paraphrased here:

1. Define utility scale by economically meaningful applications, time to solution and cost per
   quantum operation, not by qubit count alone.
2. Treat the quantum computer as a cloud-attached heterogeneous accelerator, reusing HPC and
   cloud scheduling, orchestration and resource management.
3. Put error correction, control and readout in hardened local hardware, as in network and
   wireless PHYs, not in ordinary software.
4. Keep familiar abstraction boundaries: compilers target a portable quantum ISA, and lower
   layers translate into code-specific micro-operations, controls, measurements and decoding.
5. Specialize functional units: compute regions, memories, magic-state factories, communication
   interfaces, data loaders and future arithmetic units.
6. Treat where abstractions sit and physical locality as first-order decisions, because
   bandwidth, latency, wiring, power, cooling and signal integrity decide where control, readout
   and decoding can run.

Section 2 derives a cost envelope from assumptions the authors call strawman numbers for the
reader to replace: about 1 million physical qubits, a physical cycle of about 1 µs and about
10 µs per logical operation, on the optimistic side of ranges they give as a few hundred thousand
to a few million qubits and logical cycles from under 10 µs to 10 ms and longer. At roughly $1,000
per hour, many target applications would cost tens of thousands of dollars per job of tens of
hours, and $100,000 to a few million dollars per project. Continuous operation at that rate
corresponds to about $9 million a year, about $45 million over a five-year lifetime. Assigning 60%
of that to capital gives about $27 million, which suggests a machine costing on the order of
$20 million with $7 million left for infrastructure, or about $20 per physical qubit including its
control stack. Ten times slower cycles mean ten times longer runs and a target nearer $2 per
qubit.

Section 6 concludes that, to first order, the design space is set by the cost per module, the
number of modules and the effective clock rate, which together must give a roughly constant and
economically meaningful cost per useful quantum operation, and that control is generally harder
than readout.

## Open items for this repository

1. Apply the Part 6 cost model.
   [agents/classifier/cost_model.py](../../agents/classifier/cost_model.py) marks it
   `published_not_applied`, and the methodology paper lists it as future work. Part 6 and the
   paper's envelope share one structure, runtime times an hourly rate per module, and the runtime
   is already on each estimate's Pareto frontier. Whatever rate is used is illustrative and has
   to be labelled as such.
2. Keep Part 9's targets apart from the repository's error budgets, as noted under Part 9.
3. Control and readout (Parts 5 and 10) are outside what the estimates report, so a physical
   qubit count is not evidence that a machine is buildable.
