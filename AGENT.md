Make a markdown to html converter in python. Convert an input markdown txt from stdin and output the html text on the stdout. Write blackbox tests for the program with the unittest library. Do not use a md to html converter library!
The formatting of the output should be the following:
Every html object has to start in a new line
Nested html object has to be indented with a tabulator (multiple tabulators based on the depth of the element)
If a nested html object total length is less then 32 characters then it can be written in the same line and no indentation is required
