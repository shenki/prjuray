.. Project U-Ray documentation master file, created by
   sphinx-quickstart on Mon Feb  5 11:04:37 2018.
   You can adapt this file completely to your liking, but it should at least
   contain the root `toctree` directive.

Welcome to Project U-Ray
=========================================

`Project U-Ray`_ documents the `Xilinx`_ US and US+ Series FPGA architecture to enable
development of open-source tools.  Our goal is to provide sufficient information
to develop a free and open Verilog to bitstream toolchain for these devices.

.. _Project U-Ray: https://github.com/SymbiFlow/prjuray
.. _Xilinx: http://www.xilinx.com/

.. toctree::
   :maxdepth: 2
   :caption: Xilinx US and US+ Architectures

.. toctree::
   :maxdepth: 2
   :caption: Bitstream Format

   format/bitstream_container
   format/frames
   format/crc
   format/fasm

.. toctree::
   :maxdepth: 2
   :caption: Configuration Registers

   registers/index
   registers/crc
   registers/far
   registers/fdri
   registers/fdro
   registers/cmd
   registers/ctl0
   registers/mask
   registers/stat
   registers/lout
   registers/cor0
   registers/mfwr
   registers/cbc
   registers/idcode
   registers/axss
   registers/cor1
   registers/wbstar
   registers/timer
   registers/bootsts
   registers/ctl1
   registers/bspi

.. toctree::
   :maxdepth: 2
   :caption: Documentation Methodology

   methodology/index
   methodology/tile_grid
   methodology/bit_database
   methodology/differential_analysis

.. toctree::
   :maxdepth: 2
   :caption: Primitives

   primitives/index

.. toctree::
   :maxdepth: 1
   :caption: Appendices

   zynq_jtag

